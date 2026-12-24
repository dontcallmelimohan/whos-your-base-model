"""任务 2：谱系图接口。

/api/graph 的返回形状直接对齐 Cytoscape 的 elements 语义，
前端拿到 nodes/edges 后不需要再做字段映射。
"""

from __future__ import annotations

import sqlite3
from typing import Literal

from fastapi import APIRouter, Depends, Query

from modules.lineage.traversal import DownstreamPage, build_downstream_page, build_local_graph
from shared import config, graph_read
from shared.contracts import Direction, GraphResponse, RelationType
from shared.db import get_conn

router = APIRouter(prefix="/api", tags=["graph"])


@router.get("/graph", response_model=GraphResponse)
def get_graph(
    model_id: str = Query(..., description="Focal model ID. URL-encode any slash in the query."),
    snapshot_id: str | None = Query(default=None),
    direction: Direction = Query(default=Direction.BOTH),
    depth: int = Query(default=1, ge=1, le=config.MAX_DEPTH),
    relation_type: str | None = Query(default=None),
    limit: int = Query(default=config.DEFAULT_GRAPH_NODES, ge=1, le=config.MAX_GRAPH_NODES),
    view: str = Query(default="declared", description="declared includes declared edges. completed also includes verified additions."),
    conn: sqlite3.Connection = Depends(get_conn),
) -> GraphResponse:
    snapshot = graph_read.get_snapshot(conn, snapshot_id)
    return build_local_graph(
        conn=conn,
        snapshot_id=snapshot["id"],
        root_id=model_id,
        direction=direction.value,
        depth=depth,
        relation_type=relation_type,
        limit=limit,
        view=view,
    )


@router.get("/graph/downstream", response_model=DownstreamPage)
def get_downstream_page(
    model_id: str = Query(..., description="Focal model ID."),
    snapshot_id: str | None = Query(default=None, description="Use the snapshot ID returned with the first page."),
    view: Literal["declared", "completed"] = Query(default="declared"),
    relation_type: RelationType | None = Query(default=None),
    page_size: int = Query(default=50, ge=1, le=config.MAX_PAGE_SIZE),
    after: str | None = Query(default=None, min_length=1, description="next_cursor from the preceding page."),
    conn: sqlite3.Connection = Depends(get_conn),
) -> DownstreamPage:
    """Return the distinct direct descendant count and the current page of nodes and edges ordered by model ID."""
    with conn:
        # 总数、关系和模型属性应从同一次 SQLite 读快照中取得。
        conn.execute("BEGIN")
        snapshot = graph_read.get_snapshot(conn, snapshot_id)
        return build_downstream_page(
            conn=conn,
            snapshot_id=snapshot["id"],
            root_id=model_id,
            view=view,
            relation_type=relation_type.value if relation_type is not None else None,
            page_size=page_size,
            after=after,
        )
