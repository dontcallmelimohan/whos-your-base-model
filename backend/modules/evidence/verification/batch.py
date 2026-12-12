"""Verify local models in stable ID order. Each completed model commits independently."""
import argparse
import json
from contextlib import closing

from shared import graph_read
from shared.db import connect
from shared.errors import invalid
from .runs import verify


def run_batch(snapshot_id=None, limit=None):
    if limit is not None and limit < 1:
        raise invalid("Limit must be positive.")
    with closing(connect()) as conn:
        sid = graph_read.get_snapshot(conn, snapshot_id)["id"]
        summary = dict(snapshot_id=sid, scanned_models=0, created_candidates=0, created_evidence=0)
        rows = conn.execute("SELECT model_id FROM models WHERE snapshot_id=? AND ghost=0 "
                            "ORDER BY model_id LIMIT ?", (sid, limit if limit is not None else -1))
        for (model,) in rows:
            run = verify(conn, sid, model, online=False)
            summary["scanned_models"] += 1
            for count in ("created_candidates", "created_evidence"):
                summary[count] += run[count]
        return summary


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="本地快照批量核验")
    parser.add_argument("--snapshot")
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    print(json.dumps(run_batch(args.snapshot, args.limit), ensure_ascii=False))
