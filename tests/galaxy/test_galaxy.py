from contextlib import closing
import struct

from fastapi.testclient import TestClient
import pytest

from app import create_app
from modules.galaxy import build as builder
from modules.galaxy.build import build
from shared.db import connect, init_database


@pytest.fixture()
def galaxy_client(tmp_path, monkeypatch):
    monkeypatch.setenv("PLATFORM_DB", str(tmp_path / "galaxy-test.db"))
    init_database()
    with closing(connect()) as db, db:
        db.executemany(
            "INSERT INTO snapshots(id, source, snapshot_date, rule_version) VALUES (?, 'test', '2026-12-01', 'test')",
            [("graph",), ("empty",)],
        )
        db.executemany(
            "INSERT INTO models(snapshot_id, model_id, family, downloads) VALUES ('graph', ?, ?, ?)",
            [("org/base", "base-group", 400), ("org/child", None, 80), ("org/isolated", None, 900)],
        )
        db.executemany(
            """INSERT INTO relations(id, snapshot_id, parent_id, child_id, relation_type, is_baseline, origin, status)
               VALUES (?, 'graph', ?, ?, ?, ?, ?, 'confirmed')""",
            [
                ("a", "org/base", "org/child", "finetune", 1, "declared"),
                ("b", "org/base", "org/child", "adapter", 1, "declared"),
                ("c", "org/ghost", "org/child", "merge", 1, "declared"),
                ("cycle-a", "org/cycle-a", "org/cycle-b", "unknown", 1, "declared"),
                ("cycle-b", "org/cycle-b", "org/cycle-a", "unknown", 1, "declared"),
                ("candidate", "org/base", "org/isolated", "finetune", 0, "candidate"),
            ],
        )
    with TestClient(create_app()) as client:
        yield client


def test_snapshot_layout_is_searchable_and_keeps_one_point_per_model(galaxy_client):
    assert galaxy_client.get("/api/galaxy", params={"snapshot_id": "graph"}).status_code == 409
    assert galaxy_client.get("/api/galaxy/availability").json() == {"snapshot_ids": []}
    generated = build("graph")
    assert galaxy_client.get("/api/galaxy/availability").json() == {"snapshot_ids": ["graph"]}
    meta = galaxy_client.get("/api/galaxy", params={"snapshot_id": "graph"}).json()
    assert meta == generated
    assert meta["n"] == meta["connected_total"] == 5
    version = {"snapshot_id": meta["snapshot_id"], "generation": meta["generation"]}
    coords = galaxy_client.get("/api/galaxy/points", params=version)
    assert coords.headers["content-type"] == "application/octet-stream"
    assert len(coords.content) == 10 * meta["n"]
    assert all(abs(value) <= meta["radius"] for value in struct.unpack_from("<10f", coords.content))

    matches = galaxy_client.get("/api/galaxy/search", params={**version, "q": "org/"}).json()["items"]
    by_id = {point["model_id"]: point for point in matches}
    assert set(by_id) == {"org/base", "org/child", "org/ghost", "org/cycle-a", "org/cycle-b"}
    assert by_id["org/ghost"]["kind"] == "ghost"
    assert by_id["org/base"]["direct_downstream"] == 1
    child = by_id["org/child"]
    detail = galaxy_client.get("/api/galaxy/point", params={**version, "point_index": child["point_index"]})
    assert detail.json() == child
    assert child["kind"] == "finetune"

    groups = galaxy_client.get("/api/galaxy/clusters", params=version).json()["items"]
    assert sum(group["count"] for group in groups) == meta["n"]
    for group in groups:
        point_indexes = sorted(point["point_index"] for point in matches if point["cluster"] == group["name"])
        assert point_indexes == list(range(group["start"], group["start"] + group["count"]))
    filtered = galaxy_client.get("/api/galaxy/search", params={
        **version, "q": "org/", "cluster": "base-group", "kind": "finetune",
    })
    assert filtered.json()["items"] == [child]

    ghost_params = {"snapshot_id": "graph", "model_id": "org/ghost"}
    lineage = galaxy_client.get("/api/graph", params=ghost_params)
    assert lineage.status_code == 200
    assert lineage.json()["edge_count"] == 1
    page = galaxy_client.get("/api/graph/downstream", params=ghost_params)
    assert page.status_code == 200
    assert page.json()["root_node"]["ghost"] is True


def test_regenerated_point_index_cannot_be_used_with_an_older_layout(galaxy_client):
    old = build("graph")
    current = build("graph")
    assert old["generation"] != current["generation"]
    stale = {"snapshot_id": "graph", "generation": old["generation"]}
    assert galaxy_client.get("/api/galaxy/points", params=stale).status_code == 409
    assert galaxy_client.get("/api/galaxy/point", params={**stale, "point_index": 0}).status_code == 409
    assert galaxy_client.get("/api/galaxy/clusters", params=stale).status_code == 409

    empty = build("empty")
    assert empty["n"] == empty["connected_total"] == 0
    empty_params = {"snapshot_id": "empty", "generation": empty["generation"]}
    assert galaxy_client.get("/api/galaxy/points", params=empty_params).content == b""
    assert galaxy_client.get("/api/galaxy/point", params={**empty_params, "point_index": 0}).status_code == 404


def test_sampling_prefers_connected_models_and_reports_scope(galaxy_client, monkeypatch):
    monkeypatch.setattr(builder, "MAX_POINTS", 2)
    meta = build("graph")
    assert meta["n"] == 2 and meta["connected_total"] == 5
    search = galaxy_client.get("/api/galaxy/search", params={
        "snapshot_id": "graph", "generation": meta["generation"], "q": "org/",
    })
    assert {point["model_id"] for point in search.json()["items"]} == {"org/base", "org/child"}


def test_sampling_repairs_isolated_high_ranked_endpoints(galaxy_client, monkeypatch):
    # Two disconnected stars whose high-ranking roots otherwise lose every neighbor.
    with closing(connect()) as db, db:
        for i in range(4):
            db.execute("INSERT INTO models(snapshot_id,model_id,downloads) VALUES('graph',?,?)",
                       (f"org/popular{i}", 10000-i))
            db.execute("INSERT INTO relations(id,snapshot_id,parent_id,child_id) VALUES(?,'graph',?,?)",
                       (f"edge{i}", f"org/popular{i}", f"org/rare{i}"))
    monkeypatch.setattr(builder, "MAX_POINTS", 4)
    meta = build("graph")
    assert meta["n"] == 4
    points = galaxy_client.get("/api/galaxy/search", params={
        "snapshot_id": "graph", "generation": meta["generation"], "q": "org/",
    }).json()["items"]
    assert {point["model_id"] for point in points} == {
        "org/popular0", "org/popular1", "org/rare0", "org/rare1",
    }
