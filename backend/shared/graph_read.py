"""公共读取层：图模块与分析模块共用同一套读法，避免各算一套。

边界约定（v5 四个任务都要遵守）：
    * 只有本文件直接拼 relations / models 的读取 SQL；
    * 后面的核验类扩展（如果做）只允许在这里加过滤条件，不允许在调用方各自加；
    * 返回的都是 sqlite3.Row，转成 pydantic 模型由各模块自己做。
"""

from __future__ import annotations

import sqlite3
from collections.abc import Iterable

from shared import config
from shared.errors import not_found


_SNAPSHOT_ORDER = """
    ORDER BY (s.source = 'fixtures/seed.json'),
             s.snapshot_date DESC,
             (s.source LIKE 'hubstats:%' AND length(substr(s.source, 10)) = 40
              AND substr(s.source, 10) NOT GLOB '*[^0-9a-f]*') DESC,
             (SELECT count(*) FROM models m WHERE m.snapshot_id = s.id) DESC,
             s.created_at DESC, s.id
"""


def list_snapshots(conn: sqlite3.Connection) -> list[sqlite3.Row]:
    """和默认快照同序，样例靠后，同日期优先使用固定到上游提交的快照。"""
    return conn.execute("SELECT s.* FROM snapshots s" + _SNAPSHOT_ORDER).fetchall()


def default_snapshot_id(conn: sqlite3.Connection) -> str | None:
    row = conn.execute(
        "SELECT s.id FROM snapshots s" + _SNAPSHOT_ORDER + " LIMIT 1"
    ).fetchone()
    return row["id"] if row else None


def get_snapshot(conn: sqlite3.Connection, snapshot_id: str | None) -> sqlite3.Row:
    sid = snapshot_id or default_snapshot_id(conn)
    if not sid:
        from shared.errors import not_ready

        raise not_ready("尚未导入任何数据版本，请先运行 scripts/seed.py 或调用 /api/imports")
    row = conn.execute("SELECT * FROM snapshots WHERE id = ?", (sid,)).fetchone()
    if row is None:
        raise not_found(f"数据版本不存在: {sid}")
    return row


def view_filter(view: str = "declared", alias: str = "") -> str:
    """两种视图：declared = 只读模型卡声明；completed = 再加上核验通过的候选。"""
    prefix = f"{alias}." if alias else ""
    if view == "completed":
        return (
            f"({prefix}is_baseline = 1 OR "
            f"({prefix}origin = 'candidate' AND {prefix}status = 'confirmed'))"
        )
    return f"{prefix}is_baseline = 1"


def count_models(conn: sqlite3.Connection, snapshot_id: str) -> int:
    row = conn.execute(
        "SELECT count(*) AS c FROM models WHERE snapshot_id = ?", (snapshot_id,)
    ).fetchone()
    return int(row["c"])


def count_relations(conn: sqlite3.Connection, snapshot_id: str, view: str = "declared") -> int:
    row = conn.execute(
        f"SELECT count(*) AS c FROM relations WHERE snapshot_id = ? AND {view_filter(view)}",
        (snapshot_id,),
    ).fetchone()
    return int(row["c"])


def galaxy_models(conn: sqlite3.Connection, snapshot_id: str, limit: int) -> list[sqlite3.Row]:
    """Connected models in download order, including placeholder endpoints."""
    return conn.execute(
        f"""WITH endpoints(model_id) AS (
                SELECT parent_id FROM relations WHERE snapshot_id = :sid AND {view_filter()}
                UNION
                SELECT child_id FROM relations WHERE snapshot_id = :sid AND {view_filter()}
            )
            SELECT e.model_id, m.family, m.downloads, COALESCE(m.ghost, 1) AS ghost,
                   COUNT(*) OVER () AS connected_total
            FROM endpoints e LEFT JOIN models m ON m.snapshot_id = :sid AND m.model_id = e.model_id
            ORDER BY COALESCE(m.downloads, 0) DESC, ghost, e.model_id
            LIMIT :limit""",
        {"sid": snapshot_id, "limit": limit},
    ).fetchall()


def galaxy_edges(conn: sqlite3.Connection, snapshot_id: str) -> sqlite3.Cursor:
    return conn.execute(
        f"""SELECT parent_id, child_id, relation_type FROM relations
            WHERE snapshot_id = ? AND {view_filter()}
            ORDER BY parent_id, child_id, relation_type""",
        (snapshot_id,),
    )


def get_model(conn: sqlite3.Connection, snapshot_id: str, model_id: str) -> sqlite3.Row | None:
    return conn.execute(
        "SELECT * FROM models WHERE snapshot_id = ? AND model_id = ?",
        (snapshot_id, model_id),
    ).fetchone()


def has_relation(conn: sqlite3.Connection, snapshot_id: str, model_id: str, view: str) -> bool:
    """A model without catalog attributes can still be a valid graph endpoint."""
    edge_filter = view_filter(view)
    return conn.execute(
        f"""SELECT 1 FROM relations WHERE snapshot_id=:sid AND parent_id=:model AND {edge_filter}
            UNION ALL
            SELECT 1 FROM relations WHERE snapshot_id=:sid AND child_id=:model AND {edge_filter}
            LIMIT 1""",
        {"sid": snapshot_id, "model": model_id},
    ).fetchone() is not None


def get_models(conn: sqlite3.Connection, snapshot_id: str, ids: Iterable[str]) -> dict[str, sqlite3.Row]:
    id_list = list(dict.fromkeys(ids))
    if not id_list:
        return {}
    placeholders = ",".join("?" for _ in id_list)
    rows = conn.execute(
        f"SELECT * FROM models WHERE snapshot_id = ? AND model_id IN ({placeholders})",
        (snapshot_id, *id_list),
    ).fetchall()
    return {row["model_id"]: row for row in rows}


def neighbours(
    conn: sqlite3.Connection,
    snapshot_id: str,
    node_ids: Iterable[str],
    direction: str,
    relation_type: str | None = None,
    view: str = "declared",
) -> list[sqlite3.Row]:
    """取一层邻居关系。

    direction = upstream  -> 这些节点作为下游，查它们的上游
    direction = downstream-> 这些节点作为上游，查它们的下游
    """
    ids = list(dict.fromkeys(node_ids))
    if not ids:
        return []
    placeholders = ",".join("?" for _ in ids)
    column = "child_id" if direction == "upstream" else "parent_id"
    sql = (
        f"SELECT * FROM relations WHERE snapshot_id = ? AND {column} IN ({placeholders})"
        f" AND {view_filter(view)}"
    )
    params: list[object] = [snapshot_id, *ids]
    if relation_type:
        sql += " AND relation_type = ?"
        params.append(relation_type)
    sql += " ORDER BY parent_id, child_id, relation_type"
    return conn.execute(sql, params).fetchall()


def read_downstream_page(
    conn: sqlite3.Connection,
    snapshot_id: str,
    parent_id: str,
    view: str,
    relation_type: str | None,
    page_size: int,
    after: str | None,
) -> tuple[int, list[str], list[sqlite3.Row], str | None]:
    """分页单位是下游模型；同一模型的多条关系随该模型一起返回。"""
    where = f"snapshot_id = ? AND parent_id = ? AND {view_filter(view)}"
    params: list[object] = [snapshot_id, parent_id]
    if relation_type:
        where += " AND relation_type = ?"
        params.append(relation_type)

    total = conn.execute(
        f"SELECT COUNT(DISTINCT child_id) FROM relations WHERE {where}", params
    ).fetchone()[0]

    page_where = where
    page_params = params.copy()
    if after is not None:
        page_where += " AND child_id > ?"
        page_params.append(after)
    page_rows = conn.execute(
        f"SELECT DISTINCT child_id FROM relations WHERE {page_where} ORDER BY child_id LIMIT ?",
        (*page_params, page_size + 1),
    ).fetchall()
    child_ids = [row["child_id"] for row in page_rows[:page_size]]
    if not child_ids:
        return total, [], [], None

    placeholders = ",".join("?" for _ in child_ids)
    edges = conn.execute(
        f"SELECT * FROM relations WHERE {where} AND child_id IN ({placeholders})"
        " ORDER BY child_id, relation_type",
        (*params, *child_ids),
    ).fetchall()
    next_cursor = child_ids[-1] if len(page_rows) > page_size else None
    return total, child_ids, edges, next_cursor


def all_relations(
    conn: sqlite3.Connection, snapshot_id: str, view: str = "declared"
) -> list[sqlite3.Row]:
    return conn.execute(
        f"SELECT * FROM relations WHERE snapshot_id = ? AND {view_filter(view)}"
        " ORDER BY parent_id, child_id, relation_type",
        (snapshot_id,),
    ).fetchall()


def dataset_links(conn: sqlite3.Connection, snapshot_id: str, model_id: str) -> list[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM model_datasets WHERE snapshot_id = ? AND model_id = ?"
        " ORDER BY dataset_id",
        (snapshot_id, model_id),
    ).fetchall()


def graph_limits() -> dict[str, int]:
    return {
        "max_depth": config.MAX_DEPTH,
        "max_nodes": config.MAX_GRAPH_NODES,
        "default_nodes": config.DEFAULT_GRAPH_NODES,
    }
