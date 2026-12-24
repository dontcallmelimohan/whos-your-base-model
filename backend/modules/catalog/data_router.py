"""任务 1：数据管理接口。

导入、数据版本、快照概况、数据集关联。页面只需要这几个接口。
"""

from __future__ import annotations

import sqlite3
from contextlib import asynccontextmanager

from fastapi import APIRouter, Depends, FastAPI, Query
from pydantic import BaseModel, Field

from modules.catalog import data_service as service
from modules.catalog.hubstats_sync import sync_hubstats
from modules.catalog.importer import run_import
from modules.galaxy.build import build
from modules.galaxy.storage import layout_path
from shared import graph_read
from shared.contracts import (
    DatasetUsage,
    ImportRecord,
    ImportRequest,
    ImportResult,
    ItemList,
    SnapshotOut,
    SnapshotStats,
)
from shared.db import get_conn, init_database, init_schema

@asynccontextmanager
async def catalog_lifespan(_: FastAPI):
    init_database()
    yield


router = APIRouter(prefix="/api", tags=["data"], lifespan=catalog_lifespan)


class HubStatsSyncRequest(BaseModel):
    limit: int | None = Field(default=None, ge=0, description="Defaults to 20,000. Use 0 for all models.")


class HubStatsSyncResult(ImportResult):
    updated: bool


def _pin_current_snapshot(conn: sqlite3.Connection) -> None:
    init_schema(conn)
    with conn:
        graph_read.pin_active_snapshot(conn)


def _activate_import(conn: sqlite3.Connection, snapshot_id: str, *, refresh_layout: bool = False) -> None:
    if refresh_layout or not layout_path(snapshot_id).is_file():
        build(snapshot_id)
    with conn:
        graph_read.activate_snapshot(conn, snapshot_id)


@router.post("/hubstats/sync", response_model=HubStatsSyncResult)
def sync_latest_hubstats(payload: HubStatsSyncRequest, conn: sqlite3.Connection = Depends(get_conn)) -> HubStatsSyncResult:
    _pin_current_snapshot(conn)
    result = HubStatsSyncResult(**sync_hubstats(payload.limit))
    _activate_import(conn, result.snapshot_id)
    return result


@router.post("/imports", response_model=ImportResult)
def create_import(payload: ImportRequest, conn: sqlite3.Connection = Depends(get_conn)) -> ImportResult:
    _pin_current_snapshot(conn)
    result = ImportResult(**run_import(payload.source, payload.limit, payload.snapshot_id))
    _activate_import(conn, result.snapshot_id, refresh_layout=payload.source != "hubstats")
    return result


@router.get("/imports", response_model=ItemList[ImportRecord])
def list_imports(
    limit: int = Query(default=20, ge=1, le=100),
    conn: sqlite3.Connection = Depends(get_conn),
) -> ItemList[ImportRecord]:
    items = service.recent_imports(conn, limit)
    return ItemList[ImportRecord](items=items, total=len(items), page=1, page_size=limit)


@router.get("/snapshots", response_model=ItemList[SnapshotOut])
def list_snapshots(history: bool = False, conn: sqlite3.Connection = Depends(get_conn)) -> ItemList[SnapshotOut]:
    snapshot_id = graph_read.default_snapshot_id(conn)
    if history:
        rows = conn.execute("""SELECT * FROM snapshots ORDER BY (id = ?) DESC,
                            snapshot_date DESC, created_at DESC, id""", (snapshot_id,))
    else:
        rows = [graph_read.get_snapshot(conn, snapshot_id)] if snapshot_id else []
    items = [
        SnapshotOut(
            id=row["id"],
            source=row["source"],
            snapshot_date=row["snapshot_date"],
            input_hash=row["input_hash"],
            rule_version=row["rule_version"],
            scope_note=graph_read.snapshot_scope_note(row["scope_note"]),
        )
        for row in rows
    ]
    return ItemList[SnapshotOut](items=items, total=len(items), page=1, page_size=max(len(items), 1))


@router.get("/snapshots/{snapshot_id}/stats", response_model=SnapshotStats)
def snapshot_stats(
    snapshot_id: str,
    conn: sqlite3.Connection = Depends(get_conn),
) -> SnapshotStats:
    snapshot = graph_read.get_snapshot(conn, snapshot_id)
    return service.snapshot_stats(conn, snapshot["id"])


@router.get("/datasets", response_model=ItemList[DatasetUsage])
def list_datasets(
    limit: int = Query(default=20, ge=1, le=100),
    snapshot_id: str | None = Query(default=None),
    conn: sqlite3.Connection = Depends(get_conn),
) -> ItemList[DatasetUsage]:
    snapshot = graph_read.get_snapshot(conn, snapshot_id)
    items = service.dataset_usage(conn, snapshot["id"], limit)
    return ItemList[DatasetUsage](items=items, total=len(items), page=1, page_size=limit)
