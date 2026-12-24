"""任务 1：搜索与详情。"""

from __future__ import annotations

import sqlite3
from typing import Literal

from pydantic import BaseModel, Field

from shared import graph_read
from shared.contracts import DatasetLink, ModelDetail, ModelSummary
from shared.errors import invalid, not_found


CatalogSort = Literal["downloads", "downloads_all", "likes", "created", "model_id", "relevance"]


class LicenseDeclaration(BaseModel):
    license: str | None
    license_name: str | None
    license_link: str | None
    source_field: str = "cardData"


class DeclaredParent(BaseModel):
    model_id: str
    relation_type: str
    source_field: str | None


class CatalogDetail(ModelDetail):
    license_declaration: LicenseDeclaration | None = None
    declared_parents: list[DeclaredParent] = Field(default_factory=list)


def _escape_like(text: str) -> str:
    return text.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _summary(row: sqlite3.Row) -> ModelSummary:
    return ModelSummary(
        model_id=row["model_id"],
        author=row["author"],
        pipeline=row["pipeline"],
        library=row["library"],
        downloads=row["downloads"],
        downloads_all=row["downloads_all"],
        likes=row["likes"],
        created=row["created"],
        family=row["family"] or None,
        ghost=bool(row["ghost"]),
    )


def _relevant_models(
    conn: sqlite3.Connection,
    where: str,
    params: dict[str, object],
    term: str,
    direction: str,
) -> list[sqlite3.Row]:
    lookup = {**params, "term": term, "prefix": f"{_escape_like(term)}%"}
    download_order = f"downloads {direction} NULLS LAST, model_id"
    if "/" in term:
        return conn.execute(
            f"""SELECT * FROM models WHERE {where}
                ORDER BY CASE WHEN model_id = :term COLLATE NOCASE THEN 0
                              WHEN model_id LIKE :prefix ESCAPE '\\' THEN 1 ELSE 2 END,
                         {download_order}
                LIMIT :page_size OFFSET :offset""",
            lookup,
        ).fetchall()

    # Spread similar matches across organizations and interleave name prefixes with infixes.
    return conn.execute(
        f"""WITH matches AS (
                SELECT *, instr(model_id, '/') AS separator FROM models WHERE {where}
            ), names AS (
                SELECT *,
                    substr(model_id, separator + 1) AS repo_name,
                    lower(CASE WHEN separator > 0 THEN substr(model_id, 1, separator - 1)
                               ELSE model_id END) AS organization
                FROM matches
            ), scored AS (
                SELECT *, CASE WHEN model_id = :term COLLATE NOCASE THEN 0
                               WHEN repo_name = :term COLLATE NOCASE THEN 1
                               WHEN repo_name LIKE :prefix ESCAPE '\\' THEN 2
                               WHEN repo_name LIKE :pattern ESCAPE '\\' THEN 3
                               WHEN organization LIKE :prefix ESCAPE '\\' THEN 4
                               ELSE 5 END AS quality
                FROM names
            ), organization_ranks AS (
                SELECT *, row_number() OVER (
                    PARTITION BY quality, organization ORDER BY {download_order}
                ) AS organization_position
                FROM scored
            ), match_ranks AS (
                SELECT *, row_number() OVER (
                    PARTITION BY quality ORDER BY (organization_position - 1) / 2, {download_order}
                ) AS match_position
                FROM organization_ranks
            )
            SELECT * FROM match_ranks
            ORDER BY CASE WHEN quality < 2 THEN quality WHEN quality < 4 THEN 2 ELSE 3 END,
                     CASE quality WHEN 2 THEN (match_position - 1) / 2
                                  WHEN 3 THEN match_position - 1 ELSE 0 END,
                     quality, match_position
            LIMIT :page_size OFFSET :offset""",
        lookup,
    ).fetchall()


def search_models(
    conn: sqlite3.Connection,
    snapshot_id: str,
    q: str | None,
    page: int,
    page_size: int,
    family: str | None = None,
    include_ghost: bool = True,
    sort: CatalogSort = "downloads",
    ascending: bool = False,
) -> tuple[list[ModelSummary], int]:
    if page < 1:
        raise invalid("Page must be at least 1.", {"page": page})
    if not 1 <= page_size <= 100:
        raise invalid("Page size must be between 1 and 100.", {"page_size": page_size})

    where = "snapshot_id = :snapshot_id"
    params: dict[str, object] = {"snapshot_id": snapshot_id}
    term = (q or "").strip()
    if q:
        where += " AND model_id LIKE :pattern ESCAPE '\\'"
        params["pattern"] = f"%{_escape_like(term)}%"
    if family:
        where += " AND family = :family"
        params["family"] = family
    if not include_ghost:
        where += " AND ghost = 0"

    total = int(
        conn.execute(f"SELECT count(*) AS c FROM models WHERE {where}", params).fetchone()["c"]
    )
    column = {
        "downloads": "downloads", "downloads_all": "downloads_all", "likes": "likes",
        "created": "created", "model_id": "model_id", "relevance": "downloads",
    }[sort]
    direction = "ASC" if ascending else "DESC"
    params.update(page_size=page_size, offset=(page - 1) * page_size)
    if sort == "relevance" and term:
        rows = _relevant_models(conn, where, params, term, direction)
    else:
        rows = conn.execute(
            f"""SELECT * FROM models WHERE {where}
                ORDER BY {column} {direction} NULLS LAST, model_id
                LIMIT :page_size OFFSET :offset""",
            params,
        ).fetchall()

    return [_summary(row) for row in rows], total


def model_detail(conn: sqlite3.Connection, snapshot_id: str, model_id: str) -> CatalogDetail:
    row = graph_read.get_model(conn, snapshot_id, model_id)
    if row is None:
        raise not_found(f"Model not found: {model_id}", {"snapshot_id": snapshot_id})

    links = [
        DatasetLink(
            dataset_id=link["dataset_id"],
            source_field=link["source_field"],
            raw_value=link["raw_value"],
        )
        for link in graph_read.dataset_links(conn, snapshot_id, model_id)
    ]
    declared_parents = [
        DeclaredParent(model_id=edge["parent_id"], relation_type=edge["relation_type"],
                       source_field=edge["source_field"])
        for edge in graph_read.neighbours(conn, snapshot_id, [model_id], "upstream")
    ]
    license_row = conn.execute(
        "SELECT license, license_name, license_link FROM catalog_licenses WHERE snapshot_id = ? AND model_id = ?",
        (snapshot_id, model_id),
    ).fetchone()
    return CatalogDetail(
        **_summary(row).model_dump(),
        snapshot_id=snapshot_id,
        datasets=links,
        declared_parents=declared_parents,
        license_declaration=LicenseDeclaration(**dict(license_row)) if license_row else None,
    )
