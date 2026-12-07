import json
from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app import create_app
from shared.db import connect, init_database


@pytest.fixture
def evidence_db(tmp_path, monkeypatch):
    monkeypatch.setenv("PLATFORM_DB", str(tmp_path / "verification.db"))
    init_database()
    with closing(connect()) as conn:
        conn.execute("INSERT INTO snapshots(id,source,snapshot_date,rule_version) VALUES('s','test','2026-11-11','v1')")
        conn.executemany("INSERT INTO models(snapshot_id,model_id) VALUES('s',?)",
                         [(m,) for m in ("org/child", "org/A", "org/B")])
        conn.commit()
        yield conn


@pytest.fixture
def materials(evidence_db):
    def store(model="org/child", text="", revision="s", **kwargs):
        card = dict(model_id=model, text=text, revision=revision, **kwargs)
        evidence_db.execute("INSERT OR REPLACE INTO verification_materials VALUES('s',?,?)",
                            (model, json.dumps(card)))
        evidence_db.commit()
    return store


@pytest.fixture
def verify_client(evidence_db):
    with TestClient(create_app()) as client:
        yield client
