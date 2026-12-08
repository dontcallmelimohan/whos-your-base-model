"""Build a searchable point cloud from one consistent declaration snapshot."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import NamedTemporaryFile
from uuid import uuid4

from shared import config, graph_read
from shared.errors import not_ready

from .layout import RELATIONS, Model, layout
from .storage import layout_path

MAX_POINTS = 200_000
EDGE_KIND = {relation: i for i, relation in enumerate(RELATIONS[:5])}


def build(snapshot_id: str | None = None) -> dict:
    source = config.db_path().resolve()
    if not source.is_file():
        raise not_ready("尚未找到平台数据库，请先导入快照")
    with closing(sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)) as conn:
        conn.row_factory = sqlite3.Row
        conn.execute("BEGIN")
        snapshot = graph_read.get_snapshot(conn, snapshot_id)
        sid = snapshot["id"]
        rows = graph_read.galaxy_models(conn, sid, MAX_POINTS)
        models = [Model(row["model_id"], row["family"], row["downloads"], bool(row["ghost"])) for row in rows]
        index = {model.model_id: i for i, model in enumerate(models)}
        neighbors: list[dict[int, int]] = [{} for _ in models]
        for parent_id, child_id, relation in graph_read.galaxy_edges(conn, sid):
            parent, child = index.get(parent_id), index.get(child_id)
            if parent is None or child is None:
                continue
            kind = EDGE_KIND.get(relation, 4)
            neighbors[parent][child] = min(kind, neighbors[parent].get(child, 4))

    children = [list(edges.items()) for edges in neighbors]
    result = layout(models, children)
    meta = {
        "snapshot_id": sid,
        "snapshot_date": snapshot["snapshot_date"],
        "generation": uuid4().hex,
        "n": len(result.order),
        "connected_total": rows[0]["connected_total"] if rows else 0,
        "radius": round(result.radius, 3),
        "family_count": len(result.families),
        "families": result.families[:400],
    }
    binary = b"".join(array.tobytes() for array in (result.x, result.y, result.kind, result.size))
    points = (
        (i, models[node].model_id, result.clusters[i], RELATIONS[result.kind[i]],
         models[node].downloads, len(children[node]))
        for i, node in enumerate(result.order)
    )
    target = layout_path(sid)
    target.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=target.parent, suffix=".db", delete=False) as temp:
        path = Path(temp.name)
    try:
        with closing(sqlite3.connect(path)) as conn, conn:
            conn.executescript("""
                CREATE TABLE layout (metadata TEXT NOT NULL, positions BLOB NOT NULL);
                CREATE TABLE points (
                    point_index INTEGER PRIMARY KEY,
                    model_id TEXT NOT NULL UNIQUE,
                    cluster TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    downloads INTEGER,
                    direct_downstream INTEGER NOT NULL
                );
            """)
            conn.execute("INSERT INTO layout VALUES (?, ?)", (json.dumps(meta, ensure_ascii=False), binary))
            conn.executemany("INSERT INTO points VALUES (?, ?, ?, ?, ?, ?)", points)
        path.replace(target)
    finally:
        path.unlink(missing_ok=True)
    return meta
