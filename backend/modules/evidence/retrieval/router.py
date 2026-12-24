"""任务 3：检索与候选提取接口。

只负责「读来源、提候选、存证据」；判定与入图在任务 4 的 verification/。
"""

from __future__ import annotations

import sqlite3
from fastapi import APIRouter, Depends
from shared.db import get_conn
from .pipeline import retrieve

from modules.evidence.retrieval import extract
from shared.contracts import ExtractionRequest, ExtractionResult

router = APIRouter(prefix="/api", tags=["retrieval"])


@router.post("/extractions", response_model=ExtractionResult)
def run_extraction(payload: ExtractionRequest) -> ExtractionResult:
    """Extract candidate relations and excerpts from local model cards. Repeated requests are idempotent."""
    result = extract.extract_candidates(payload.snapshot_id, payload.source)
    return ExtractionResult(**result)



@router.get("/evidence/search")
def search(model_id: str, snapshot_id: str | None = None, parent_id: str | None = None,
           online: bool = True, conn: sqlite3.Connection = Depends(get_conn)):
    return retrieve(conn, snapshot_id, model_id, parent_id, online)
