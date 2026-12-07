"""Index the pinned Model Biome shard; --all indexes all records instead of six demo cases."""
import argparse
import ast
import hashlib
import json
from contextlib import closing
from pathlib import Path

import duckdb

from shared import config
from shared.db import connect, init_schema
from .rules import RULE_VERSION, stable_id
from .sources import ID

REVISION = "29a44d0cda88373a48dd1d321d73967cd5c30420"
SHA256 = "e7adbc07a7e4e4ab83f63747a8aadbc3356a1ea2a832da550d0a5182fb0cf3f4"
SOURCE = "modelbiome:" + REVISION
SNAPSHOT = "modelbiome-0000-" + REVISION[:12]
DATA_URL = ("https://huggingface.co/datasets/modelbiome/ai_ecosystem_withmodelcards/"
            f"blob/{REVISION}/default/partial-train/0000.parquet")
CASES = ("stabilityai/stable-video-diffusion-img2vid-xt", "stabilityai/stable-video-diffusion-img2vid",
         "Nitral-AI/Irixxed-Magcap-12B-Slerp", "DreadPoor/Irix-12B-Model_Stock",
         "Nitral-AI/Violet_Magcap-12B", "Aitrepreneur/FLX")
PARENTS = {"finetune_parent": "finetune", "adapter_parent": "adapter",
           "quantized_parent": "quantized", "merge_parent": "merge", "parent_model": "unknown"}


def values(raw):
    parsed = ast.literal_eval(raw) if raw else []
    return [v for v in parsed if isinstance(v, str)] if isinstance(parsed, list) else []


def index_row(conn, sid, row):
    model = row["model_id"]
    conn.execute("""INSERT INTO models(snapshot_id,model_id,author,created,pipeline,ghost)
                    VALUES(?,?,?,?,?,0) ON CONFLICT(snapshot_id,model_id) DO UPDATE SET
                    created=excluded.created,pipeline=excluded.pipeline,ghost=0,author=excluded.author""",
                 (sid, model, model.partition("/")[0], row["createdAt"], row["pipeline_tag"]))
    fields = {key: values(row[key]) for key in PARENTS}
    typed = set()
    for key, parents in fields.items():
        kind = PARENTS[key]
        for parent in parents:
            if not ID.fullmatch(parent) or parent == model or (kind == "unknown" and parent in typed):
                continue
            typed.add(parent)
            conn.execute("INSERT OR IGNORE INTO models(snapshot_id,model_id,ghost) VALUES(?,?,1)",
                         (sid, parent))
            conn.execute("""INSERT OR IGNORE INTO relations
                (id,snapshot_id,parent_id,child_id,relation_type,source_field) VALUES(?,?,?,?,?,?)""",
                (stable_id("rel", sid, parent, model, kind), sid, parent, model, kind, key))
    licenses = values(row["licenses"])
    card = dict(model_id=model, text=row["modelCard"] or "", revision=SOURCE, parent_fields=fields,
                path=DATA_URL + f"#modelCard/{model}", field_path=DATA_URL + f"#licenses/{model}",
                license_fields={"license": licenses} if licenses else {})
    conn.execute("INSERT OR REPLACE INTO verification_materials VALUES(?,?,?)",
                 (sid, model, json.dumps(card, ensure_ascii=False)))


def import_shard(path, full=False):
    digest = hashlib.sha256()
    with path.open("rb") as src:
        for chunk in iter(lambda: src.read(1 << 20), b""):
            digest.update(chunk)
    if digest.hexdigest() != SHA256:
        raise ValueError("Model Biome 分片与固定版本的 SHA-256 不符")
    sid = SNAPSHOT + ("-full" if full else "-cases")
    with closing(connect()) as conn, duckdb.connect() as db:
        init_schema(conn)
        db.read_parquet(str(path)).create_view("shard")
        total, bodies = db.execute("SELECT count(*), count(*) FILTER (WHERE length(trim(modelCard))>0) FROM shard").fetchone()
        subset = "" if full else " WHERE model_id IN (SELECT unnest(?))"
        rows = db.execute("SELECT * FROM shard" + subset, [] if full else [CASES])
        names = [d[0] for d in rows.description]
        note = f"Model Biome 0000 分片共 {total:,} 条，{bodies:,} 条带正文；" + (
            "全分片及其声明上游" if full else "选取 6 个验收仓库及其声明上游")
        with conn:
            conn.execute("""INSERT OR IGNORE INTO snapshots
                (id,source,snapshot_date,input_hash,rule_version,scope_note) VALUES(?,?,?,?,?,?)""",
                (sid, SOURCE, "2025-08-07", SHA256, RULE_VERSION, note))
            while batch := rows.fetchmany(512):
                for row in batch:
                    index_row(conn, sid, dict(zip(names, row)))
    return sid


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--file", type=Path, default=config.data_dir() / "raw/modelbiome_partial_0000.parquet")
    parser.add_argument("--all", action="store_true")
    args = parser.parse_args()
    print(import_shard(args.file, args.all))
