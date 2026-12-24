"""公共读取层：图模块与分析模块共用同一套读法，避免各算一套。

边界约定（v5 四个任务都要遵守）：
    * 只有本文件直接拼 relations / models 的读取 SQL；
    * 后面的核验类扩展（如果做）只允许在这里加过滤条件，不允许在调用方各自加；
    * 返回的都是 sqlite3.Row，转成 pydantic 模型由各模块自己做。
"""

from __future__ import annotations

import re
import sqlite3
from collections.abc import Iterable

from shared import config
from shared.contracts import RelationType, TypeBucket
from shared.errors import not_found


_SNAPSHOT_ORDER = """
    ORDER BY (s.source = 'fixtures/seed.json'),
             s.snapshot_date DESC,
             (s.source LIKE 'hubstats:%' AND length(substr(s.source, 10)) = 40
              AND substr(s.source, 10) NOT GLOB '*[^0-9a-f]*') DESC,
             (SELECT count(*) FROM models m WHERE m.snapshot_id = s.id) DESC,
             s.created_at DESC, s.id
"""


def snapshot_scope_note(note: str | None) -> str | None:
    """Translate generated legacy provenance without rewriting stored snapshots."""
    if not note:
        return note
    translations = {
        "12 条关系的样例图，含多上游、环、占位上游与模型—数据集关联；仅用于开发与测试":
            "Demonstration graph with 12 declared edges, multi-parent models, cycles, ID-only nodes, and dataset links.",
        "；关系来自模型卡声明的 base_model 标签；集合外上游以占位节点保留":
            ". Edges come from model-card base_model tags. Parents outside the sample are represented by ID.",
        "，缺少记录的上游保留为占位节点。关系来自 baseModels 或 base_model 标签。":
            ". Parents without metadata are represented by ID. Edges come from baseModels or base_model tags.",
        "日期取自本地文件修改时间。": " The snapshot date is the local file modification date.",
        "全量模型": "All models in the source",
        "每个上游保留下载量最高的 25 个下游；关系类型不可知，记为 unknown":
            "retain the 25 most downloaded children per parent. Relation types are unknown.",
        "全分片及其声明上游": "full shard and declared parents",
        "选取 6 个验收仓库及其声明上游": "six evaluation repositories and their declared parents",
    }
    for source, english in translations.items():
        note = note.replace(source, english)
    note = re.sub(r"hub-stats dump 按下载量取前 ([\d,]+) 个带 baseModels 的模型",
                  r"Top \1 models with baseModels in hub-stats, ranked by downloads", note)
    note = re.sub(r"按下载量取前 ([\d,]+) 个模型，另收录它们可找到的直接上游",
                  r"Top \1 models by downloads and their known direct parents", note)
    note = re.sub(r"取 model-family-tree children_top 前 ([\d,]+) 个上游，",
                  r"For the top \1 parents in model-family-tree children_top, ", note)
    return re.sub(r"Model Biome 0000 分片共 ([\d,]+) 条，([\d,]+) 条带正文；",
                  r"Model Biome shard 0000 has \1 rows, including \2 with card text. Coverage: ", note)


def default_snapshot_id(conn: sqlite3.Connection) -> str | None:
    active = conn.execute("SELECT snapshot_id FROM active_snapshot WHERE singleton = 1").fetchone()
    if active is not None:
        return active["snapshot_id"]
    row = conn.execute(
        "SELECT s.id FROM snapshots s" + _SNAPSHOT_ORDER + " LIMIT 1"
    ).fetchone()
    return row["id"] if row else None


def pin_active_snapshot(conn: sqlite3.Connection) -> None:
    """Preserve the current snapshot while a replacement is imported."""
    conn.execute(
        "INSERT OR IGNORE INTO active_snapshot (singleton, snapshot_id) VALUES (1, ?)",
        (default_snapshot_id(conn),),
    )


def activate_snapshot(conn: sqlite3.Connection, snapshot_id: str) -> None:
    conn.execute(
        """INSERT INTO active_snapshot (singleton, snapshot_id) VALUES (1, ?)
           ON CONFLICT(singleton) DO UPDATE SET snapshot_id = excluded.snapshot_id""",
        (snapshot_id,),
    )


def get_snapshot(conn: sqlite3.Connection, snapshot_id: str | None) -> sqlite3.Row:
    sid = snapshot_id or default_snapshot_id(conn)
    if not sid:
        from shared.errors import not_ready

        raise not_ready("No snapshots available. Import a dataset first.")
    row = conn.execute("SELECT * FROM snapshots WHERE id = ?", (sid,)).fetchone()
    if row is None:
        raise not_found(f"Snapshot not found: {sid}")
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


def relation_type_distribution(
    conn: sqlite3.Connection, snapshot_id: str, view: str = "declared"
) -> list[TypeBucket]:
    rows = conn.execute(
        f"""SELECT relation_type, count(*) AS count FROM relations
            WHERE snapshot_id = ? AND {view_filter(view)}
            GROUP BY relation_type ORDER BY count DESC, relation_type""",
        (snapshot_id,),
    )
    buckets: list[TypeBucket] = []
    for row in rows:
        try:
            relation_type = RelationType(row["relation_type"])
        except ValueError:
            relation_type = RelationType.UNKNOWN
        buckets.append(TypeBucket(type=relation_type, count=int(row["count"])))
    return buckets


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
