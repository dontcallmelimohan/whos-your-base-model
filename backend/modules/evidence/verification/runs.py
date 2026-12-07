"""Save each scan and update the completed graph in one transaction."""
import json

from shared import graph_read
from shared.errors import invalid, not_found
from ..retrieval.pipeline import retrieve


def verify(conn, snapshot_id=None, model_id=None, parent_id=None, relation_id=None, online=False):
    if relation_id:
        edge = conn.execute("SELECT * FROM relations WHERE id=?", (relation_id,)).fetchone()
        if not edge:
            raise not_found("关系不存在")
        if ((snapshot_id and edge["snapshot_id"] != snapshot_id)
                or (model_id and model_id != edge["child_id"]) or (parent_id and parent_id != edge["parent_id"])):
            raise invalid("关系与指定快照或模型不一致")
        snapshot_id, model_id, parent_id = edge["snapshot_id"], edge["child_id"], edge["parent_id"]
    if not model_id:
        raise invalid("需要 model_id 或 relation_id")
    result = retrieve(conn, snapshot_id, model_id, parent_id, online)
    if relation_id:
        result["relations"] = [d for d in result["relations"] if d["relation_id"] == relation_id]
    sid = result["snapshot_id"]
    with conn:
        conn.execute("BEGIN IMMEDIATE")
        run = conn.execute("""INSERT INTO verification_runs(snapshot_id,model_id,parent_id,result)
                              VALUES(?,?,?,'{}')""", (sid, model_id, parent_id)).lastrowid
        ids = {e["relation_id"] for e in result["evidence"]}
        new_edges = new_evidence = 0
        for decision in result["relations"]:
            rel = decision["relation_id"]
            parent, kind = decision["parent_id"], decision["relation_type"]
            if rel in ids and result["in_snapshot"]:
                cur = conn.execute("""INSERT OR IGNORE INTO relations
                    (id,snapshot_id,parent_id,child_id,relation_type,is_baseline,source_field,origin,status)
                    VALUES(?,?,?,?,?,0,?,'candidate','pending')""",
                    (rel, sid, parent, model_id, kind, decision["rule_id"]))
                new_edges += cur.rowcount
            existing = conn.execute("SELECT is_baseline FROM relations WHERE id=?", (rel,)).fetchone()
            if existing is None:
                decision["graph_status"] = "absent"
                continue
            eligible = decision["publishable"]
            status = "confirmed" if eligible else "rejected" if decision["verdict"] == "refute" else "unknown"
            conn.execute("UPDATE relations SET status=? WHERE id=? AND is_baseline=0", (status, rel))
            decision["graph_status"] = "declared" if existing[0] else status
            conn.execute("""INSERT INTO verification_decisions VALUES(?,?,?,?)
                ON CONFLICT(relation_id) DO UPDATE SET run_id=excluded.run_id,
                    publishable=excluded.publishable, evidence_ids=excluded.evidence_ids""",
                (rel, run, eligible, json.dumps(decision["publication_evidence_ids"])))
        for e in result["evidence"]:
            cur = conn.execute("""INSERT OR IGNORE INTO evidence
                (id,relation_id,snapshot_id,source_type,source_path,locator,quote,revision)
                VALUES(:id,:relation_id,:snapshot_id,:source_type,:source_path,:locator,:quote,:revision)""",
                dict(e, snapshot_id=sid))
            new_evidence += cur.rowcount
        result.update(run_id=run, created_candidates=new_edges, created_evidence=new_evidence)
        conn.execute("UPDATE verification_runs SET result=? WHERE id=?",
                     (json.dumps(result, ensure_ascii=False), run))
    return result


def latest(conn, snapshot_id, model_id, parent_id=None):
    sid = graph_read.get_snapshot(conn, snapshot_id)["id"]
    sql = "SELECT result FROM verification_runs WHERE snapshot_id=? AND model_id=?"
    params = [sid, model_id]
    if parent_id:
        sql += " AND (parent_id IS NULL OR parent_id=?)"
        params.append(parent_id)
    else:
        sql += " AND parent_id IS NULL"
    row = conn.execute(sql + " ORDER BY id DESC LIMIT 1", params).fetchone()
    if not row:
        return None
    result = json.loads(row[0])
    if parent_id:
        result["relations"] = [d for d in result["relations"] if d["parent_id"] == parent_id]
        if not result["relations"]:
            return None
    return result
