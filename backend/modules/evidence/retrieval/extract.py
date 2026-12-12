"""Compatibility endpoint for extracting (without publishing) the frozen example cards."""
from contextlib import closing

from shared import graph_read
from shared.db import connect, init_schema
from shared.errors import not_ready
from .pipeline import retrieve
from .sources import load_local_cards


def extract_candidates(snapshot_id=None, source="fixtures"):
    with closing(connect()) as conn:
        init_schema(conn)
        snap = graph_read.get_snapshot(conn, snapshot_id)
        if source != "fixtures" or snap["source"] != "fixtures/seed.json":
            raise not_ready("Candidate extraction is available for fixture snapshots. Use /api/verifications for other sources.",
                            {"allowed": ["fixtures"]})
        sid = snap["id"]
        result = dict(snapshot_id=sid, source=source, scanned_models=0,
                      created_candidates=0, created_evidence=0, skipped_declared=0)
        with conn:
            for card in load_local_cards():
                model = card["model_id"]
                if not graph_read.get_model(conn, sid, model):
                    continue
                report = retrieve(conn, sid, model)
                result["scanned_models"] += 1
                for d in report["relations"]:
                    own = [e for e in report["evidence"] if e["relation_id"] == d["relation_id"]
                           and e["source_type"] != "model_field"]
                    if not own:
                        continue
                    cur = conn.execute("""INSERT OR IGNORE INTO relations
                        (id,snapshot_id,parent_id,child_id,relation_type,is_baseline,source_field,origin,status)
                        VALUES(?,?,?,?,?,0,?,'candidate','pending')""",
                        (d["relation_id"], sid, d["parent_id"], model, d["relation_type"], own[0]["rule_id"]))
                    result["created_candidates"] += cur.rowcount
                    existing = conn.execute("SELECT is_baseline FROM relations WHERE id=?",
                                            (d["relation_id"],)).fetchone()
                    result["skipped_declared"] += existing[0]
                    for e in own:
                        cur = conn.execute("""INSERT OR IGNORE INTO evidence
                            (id,relation_id,snapshot_id,source_type,source_path,locator,quote,revision)
                            VALUES(:id,:relation_id,:snapshot_id,:source_type,:source_path,:locator,:quote,:revision)""",
                            dict(e, snapshot_id=sid))
                        result["created_evidence"] += cur.rowcount
        return result
