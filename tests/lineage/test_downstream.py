from contextlib import closing

import pytest
from fastapi.testclient import TestClient

from app import create_app
from shared.db import connect, init_database


ROOT = "test/base"
SNAPSHOT = "large-branch"
CHILDREN = [f"test/child-{index:04d}" for index in range(1200)]
PATH = "/api/graph/downstream"


@pytest.fixture()
def downstream_client(tmp_path, monkeypatch):
    database = tmp_path / "downstream.db"
    monkeypatch.setenv("PLATFORM_DB", str(database))
    init_database(database)

    with closing(connect(database)) as conn, conn:
        conn.executemany(
            "INSERT INTO snapshots (id, source, snapshot_date, rule_version) VALUES (?, 'test', ?, 'test')",
            [(SNAPSHOT, "2026-11-11"), ("other-snapshot", "2026-11-10")],
        )
        conn.executemany(
            "INSERT INTO models (snapshot_id, model_id) VALUES (?, ?)",
            [(SNAPSHOT, model_id) for model_id in [ROOT, *CHILDREN[:-1]]]
            + [("other-snapshot", ROOT)],
        )
        conn.executemany(
            """INSERT INTO relations
               (id, snapshot_id, parent_id, child_id, relation_type, is_baseline, origin, status)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            [
                (child, SNAPSHOT, ROOT, child, "finetune", 1, "declared", "confirmed")
                for child in reversed(CHILDREN)
            ]
            + [
                ("parallel", SNAPSHOT, ROOT, CHILDREN[0], "adapter", 1, "declared", "confirmed"),
                ("grandchild", SNAPSHOT, CHILDREN[0], "test/grandchild", "finetune", 1, "declared", "confirmed"),
                ("confirmed", SNAPSHOT, ROOT, "test/confirmed", "adapter", 0, "candidate", "confirmed"),
                ("pending", SNAPSHOT, ROOT, "test/pending", "adapter", 0, "candidate", "pending"),
                ("other", "other-snapshot", ROOT, "test/other", "finetune", 1, "declared", "confirmed"),
            ],
        )

    with TestClient(create_app()) as client:
        yield client


def test_pages_cover_all_direct_downstream_models_once(downstream_client):
    params = {"model_id": ROOT, "page_size": 73}
    for start in range(0, len(CHILDREN), 73):
        response = downstream_client.get(PATH, params=params)
        assert response.status_code == 200
        body = response.json()
        expected = CHILDREN[start:start + 73]
        assert body["snapshot_id"] == SNAPSHOT
        assert body["root"] == ROOT
        assert body["root_node"]["id"] == ROOT
        assert body["total"] == 1200
        assert [node["id"] for node in body["nodes"]] == expected
        assert {edge["target"] for edge in body["edges"]} == set(expected)
        assert {edge["source"] for edge in body["edges"]} == {ROOT}
        assert len(body["edges"]) == len(expected) + (1 if start == 0 else 0)

        if start + 73 >= len(CHILDREN):
            assert body["next_cursor"] is None
            assert body["nodes"][-1]["ghost"] is True
        else:
            assert body["next_cursor"] == expected[-1]
            params["snapshot_id"] = body["snapshot_id"]
            params["after"] = body["next_cursor"]


def test_view_and_type_filter_apply_to_total_nodes_and_edges(downstream_client):
    params = {"model_id": ROOT, "relation_type": "adapter", "page_size": 1}
    declared = downstream_client.get(PATH, params=params).json()
    assert declared["total"] == 1
    assert [edge["id"] for edge in declared["edges"]] == ["parallel"]
    assert declared["next_cursor"] is None

    completed = downstream_client.get(PATH, params={**params, "view": "completed"}).json()
    assert completed["total"] == 2
    assert [node["id"] for node in completed["nodes"]] == [CHILDREN[0]]
    assert [edge["id"] for edge in completed["edges"]] == ["parallel"]
    assert completed["next_cursor"] == CHILDREN[0]

    last = downstream_client.get(
        PATH, params={**params, "view": "completed", "after": completed["next_cursor"]}
    ).json()
    assert last["total"] == 2
    assert [node["id"] for node in last["nodes"]] == ["test/confirmed"]
    assert [edge["id"] for edge in last["edges"]] == ["confirmed"]
    assert last["next_cursor"] is None


def test_requested_snapshot_is_used_for_the_page(downstream_client):
    body = downstream_client.get(PATH, params={"model_id": ROOT, "snapshot_id": "other-snapshot"}).json()
    assert body["snapshot_id"] == "other-snapshot"
    assert body["total"] == 1
    assert [node["id"] for node in body["nodes"]] == ["test/other"]


@pytest.mark.parametrize(
    ("model_id", "after", "total"),
    [(CHILDREN[1], None, 0), (ROOT, CHILDREN[-1], 1200)],
)
def test_empty_page_keeps_the_total(downstream_client, model_id, after, total):
    params = {"model_id": model_id}
    if after is not None:
        params["after"] = after
    body = downstream_client.get(PATH, params=params).json()
    assert body["total"] == total
    assert body["nodes"] == []
    assert body["edges"] == []
    assert body["next_cursor"] is None


@pytest.mark.parametrize(
    ("params", "status"),
    [
        ({"model_id": "test/unknown"}, 404),
        ({"snapshot_id": "missing"}, 404),
        ({"page_size": 101}, 400),
        ({"view": "custom"}, 400),
        ({"relation_type": "custom"}, 400),
    ],
)
def test_downstream_page_errors(client, params, status):
    response = client.get(PATH, params={"model_id": "Qwen/Qwen2.5-7B", **params})
    assert response.status_code == status
