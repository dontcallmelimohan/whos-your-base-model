"""Save each scan and update the completed graph in one transaction."""
import json

from shared import graph_read
from shared.errors import invalid, not_found
from ..retrieval.pipeline import retrieve


_LEGACY_VERDICT_TEXT = {
    "直接上游、关系类型或肯定与否在来源间不一致": "Sources disagree on the direct parent, relation type, or whether the relation holds.",
    "原文明确否认该关系或指向另一直接上游": "A source explicitly refutes the relation or identifies a different direct parent.",
    "原文或配置明确给出直接上游和衍生方式": "A source explicitly identifies the direct parent and relation type.",
    "；部分来源未能读取，暂缓入图": " Some sources were unavailable, so the edge was excluded.",
    "来源未能读取": "A source could not be read.",
    "缺少独立且方向、类型明确的证据": "No independent evidence establishes the direction and relation type.",
    "已查来源中未定位到直接上游证据": "The inspected sources contain no direct-parent evidence.",
}


def stored_report(raw: str) -> dict:
    report = json.loads(raw)
    for relation in report.get("relations", ()):
        if reason := relation.get("reason"):
            for source, english in _LEGACY_VERDICT_TEXT.items():
                reason = reason.replace(source, english)
            relation["reason"] = reason
    legacy_failures = {
        "本地未收录正文或配置": "No local model-card text or configuration.",
        "无效的仓库 ID": "Invalid repository ID.",
        "缺少仓库提交 SHA": "Repository commit SHA is unavailable.",
        "文件超过 2 MiB": "File exceeds 2 MiB.",
        "模型卡 YAML 未闭合": "Model-card YAML is unterminated.",
        "元数据不是映射": "The metadata must be a mapping.",
    }
    for failure in report.get("failures", ()):
        if failure.get("detail") in legacy_failures:
            failure["detail"] = legacy_failures[failure["detail"]]
    return report


def verify(conn, snapshot_id=None, model_id=None, parent_id=None, relation_id=None, online=False, use_llm=False):
    if relation_id:
        edge = conn.execute("SELECT * FROM relations WHERE id=?", (relation_id,)).fetchone()
        if not edge:
            raise not_found("Relation not found.")
        if ((snapshot_id and edge["snapshot_id"] != snapshot_id)
                or (model_id and model_id != edge["child_id"]) or (parent_id and parent_id != edge["parent_id"])):
            raise invalid("The relation does not match the given snapshot or model.")
        snapshot_id, model_id, parent_id = edge["snapshot_id"], edge["child_id"], edge["parent_id"]
    if not model_id:
        raise invalid("Provide model_id or relation_id.")
    result = retrieve(conn, snapshot_id, model_id, parent_id, online, use_llm)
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
    result = stored_report(row[0])
    if parent_id:
        result["relations"] = [d for d in result["relations"] if d["parent_id"] == parent_id]
        if not result["relations"]:
            return None
    return result


def latest_for_relation(conn, snapshot_id, relation_id):
    edge = conn.execute("SELECT snapshot_id FROM relations WHERE id=?", (relation_id,)).fetchone()
    if edge is None or (snapshot_id and edge["snapshot_id"] != snapshot_id):
        raise not_found("Relation not found in this snapshot.")
    row = conn.execute("""
        SELECT r.result FROM verification_decisions d
        JOIN verification_runs r ON r.id=d.run_id
        WHERE d.relation_id=? AND r.snapshot_id=?
    """, (relation_id, edge["snapshot_id"])).fetchone()
    return stored_report(row["result"]) if row else None
