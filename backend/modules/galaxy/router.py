"""Galaxy metadata, compact point coordinates and lookup within a snapshot."""

from contextlib import contextmanager
import json
import sqlite3

from fastapi import APIRouter, Depends, Query, Response

from shared import graph_read
from shared.db import get_conn
from shared.errors import invalid, not_found, not_ready

from .storage import layout_path, read_layout

router = APIRouter(prefix="/api/galaxy", tags=["galaxy"])


@contextmanager
def _open(conn: sqlite3.Connection, snapshot_id: str | None, generation: str | None = None):
    snapshot = graph_read.get_snapshot(conn, snapshot_id)
    with read_layout(snapshot["id"]) as artifact:
        meta = json.loads(artifact.execute("SELECT metadata FROM layout").fetchone()[0])
        if generation is not None and generation != meta["generation"]:
            raise not_ready("The layout has changed. Reload the map.")
        yield artifact, meta


@router.get("")
def metadata(snapshot_id: str | None = None, conn: sqlite3.Connection = Depends(get_conn)):
    with _open(conn, snapshot_id) as (_, meta):
        return meta


@router.get("/availability")
def available_layouts(conn: sqlite3.Connection = Depends(get_conn)):
    snapshot_id = graph_read.default_snapshot_id(conn)
    return {"snapshot_ids": [snapshot_id] if snapshot_id and layout_path(snapshot_id).is_file() else []}


@router.get("/points")
def positions(snapshot_id: str, generation: str, conn: sqlite3.Connection = Depends(get_conn)):
    with _open(conn, snapshot_id, generation) as (artifact, _):
        data = artifact.execute("SELECT positions FROM layout").fetchone()[0]
    return Response(data, media_type="application/octet-stream")


@router.get("/search")
def search(snapshot_id: str, generation: str, cluster: str | None = None, kind: str | None = None,
           q: str = Query(min_length=1, max_length=200),
           conn: sqlite3.Connection = Depends(get_conn)):
    term = q.strip()
    if not term:
        raise invalid("Enter a model ID or keyword.")
    with _open(conn, snapshot_id, generation) as (artifact, _):
        rows = artifact.execute("""
            SELECT * FROM points WHERE instr(lower(model_id), lower(:q)) > 0
              AND (:cluster IS NULL OR cluster = :cluster) AND (:kind IS NULL OR kind = :kind)
            ORDER BY lower(model_id) = lower(:q) DESC, length(model_id), model_id
            LIMIT 12
        """, {"q": term, "cluster": cluster, "kind": kind}).fetchall()
    return {"items": [dict(row) for row in rows]}


@router.get("/clusters")
def clusters(snapshot_id: str, generation: str, conn: sqlite3.Connection = Depends(get_conn)):
    # Points are stored in contiguous blocks by cluster by both the original and current builder.
    with _open(conn, snapshot_id, generation) as (artifact, _):
        rows = artifact.execute("""
            SELECT cluster AS name, min(point_index) AS start, count(*) AS count
            FROM points GROUP BY cluster ORDER BY count DESC, name COLLATE NOCASE
        """).fetchall()
    return {"items": [dict(row) for row in rows]}


@router.get("/point")
def point(snapshot_id: str, generation: str, model_id: str | None = None,
          point_index: int | None = Query(default=None, ge=0), conn: sqlite3.Connection = Depends(get_conn)):
    if (point_index is None) == (model_id is None):
        raise invalid("Specify either a model ID or a point index.")
    with _open(conn, snapshot_id, generation) as (artifact, _):
        if point_index is not None:
            row = artifact.execute("SELECT * FROM points WHERE point_index = ?", (point_index,)).fetchone()
        else:
            row = artifact.execute("SELECT * FROM points WHERE model_id = ?", (model_id,)).fetchone()
    if row is None:
        raise not_found("Model not found in this map.")
    return dict(row)
