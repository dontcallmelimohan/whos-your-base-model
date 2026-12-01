"""Import a local catalog material index for a selected snapshot."""
import argparse
import json
from contextlib import closing
from pathlib import Path

from shared import graph_read
from shared.db import connect, init_schema


def import_index(path: Path):
    index = json.loads(path.read_text(encoding="utf-8-sig"))
    with closing(connect()) as conn:
        init_schema(conn)
        snapshot = graph_read.get_snapshot(conn, index["snapshot_id"])
        sid = snapshot["id"]
        if snapshot["source"].startswith("modelbiome:"):
            raise ValueError("固定 Model Biome 材料由分片导入器维护")
        with conn:
            for card in index["cards"]:
                model = card["model_id"]
                if not graph_read.get_model(conn, sid, model):
                    raise ValueError(f"快照中没有 {model}")
                conn.execute("INSERT OR REPLACE INTO verification_materials VALUES(?,?,?)",
                             (sid, model, json.dumps(card, ensure_ascii=False)))
    return len(index["cards"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("file", type=Path)
    print(import_index(parser.parse_args().file))
