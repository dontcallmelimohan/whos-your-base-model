"""Same-snapshot, same-filter direct-degree changes and their publication evidence."""
import csv
import io
import json

from shared import graph_read

COLUMNS = ("snapshot_id", "relation_filter", "relation_id", "parent_id", "child_id",
           "relation_type", "declared_direct", "completed_direct", "delta", "evidence_ids", "run_id")


def change_rows(conn, sid, kind=None):
    condition = "AND r.relation_type=:kind" if kind else ""
    params = {"sid": sid, "kind": kind}
    rows = conn.execute(f"""
        WITH added AS (
            SELECT r.*, d.evidence_ids, d.run_id FROM relations r
            JOIN verification_decisions d ON d.relation_id=r.id AND d.publishable=1
            WHERE r.snapshot_id=:sid AND r.is_baseline=0 AND {graph_read.view_filter("completed","r")}
            {condition}
        ), degrees AS (
            SELECT r.parent_id,
              count(DISTINCT CASE WHEN {graph_read.view_filter("declared","r")} THEN r.child_id END) AS before,
              count(DISTINCT r.child_id) AS after
            FROM relations r WHERE r.snapshot_id=:sid AND r.parent_id IN (SELECT parent_id FROM added)
              AND {graph_read.view_filter("completed","r")} {condition} GROUP BY r.parent_id
        )
        SELECT a.id,a.parent_id,a.child_id,a.relation_type,d.before,d.after,a.evidence_ids,a.run_id
        FROM added a JOIN degrees d USING(parent_id) ORDER BY a.parent_id,a.child_id,a.relation_type
    """, params)
    return [dict(snapshot_id=sid, relation_filter=kind or "all", relation_id=r[0], parent_id=r[1],
                 child_id=r[2], relation_type=r[3], declared_direct=r[4], completed_direct=r[5],
                 delta=r[5]-r[4], evidence_ids=json.loads(r[6]), run_id=r[7]) for r in rows]


def changes_csv(rows):
    stream = io.StringIO(newline="")
    writer = csv.DictWriter(stream, fieldnames=COLUMNS)
    writer.writeheader()
    for row in rows:
        writer.writerow(dict(row, evidence_ids=" ".join(row["evidence_ids"])))
    return stream.getvalue()
