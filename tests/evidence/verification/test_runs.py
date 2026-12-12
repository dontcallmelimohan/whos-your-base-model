import csv
import io

from modules.evidence.verification.batch import run_batch


def run(client, **extra):
    response = client.post("/api/verifications", json={"model_id": "org/child", "snapshot_id": "s",
                                                      "online": False, **extra})
    assert response.status_code == 200, response.text
    return response.json()


def test_repeat_and_csv_trace_to_same_run(verify_client, materials):
    materials(text="This model was fine-tuned from [Base [7B]](https://huggingface.co/org/A).")
    first = run(verify_client)
    second = run(verify_client, relation_id=first["relations"][0]["relation_id"])
    assert second["created_candidates"] == second["created_evidence"] == 0
    r = second["relations"][0]
    assert r["graph_status"] == "confirmed" and r["verdict"] == "support"
    verification_url = f"/api/relations/{r['relation_id']}/verification"
    assert verify_client.get(verification_url, params={"snapshot_id": "s"}).json() == second
    assert verify_client.get(verification_url, params={"snapshot_id": "other"}).status_code == 404
    for view, n in (("declared", 0), ("completed", 1)):
        g = verify_client.get("/api/graph", params={"snapshot_id":"s", "model_id":"org/child","view":view}).json()
        assert g["edge_count"] == n
    url = "/api/analysis/changes.csv?snapshot_id=s&relation_type=finetune"
    row, = csv.DictReader(io.StringIO(verify_client.get(url).text))
    assert (row["declared_direct"], row["completed_direct"], row["delta"]) == ("0","1","1")
    saved = verify_client.get("/api/verifications/" + row["run_id"]).json()
    assert row["evidence_ids"] == saved["evidence"][0]["id"]
    assert not verify_client.get("/api/analysis/changes?snapshot_id=s&relation_type=merge").json()["items"]


def test_recheck_conflict_retracts_candidate_but_retains_history(verify_client, materials):
    materials(text="This model was fine-tuned from org/A.")
    first = run(verify_client)
    materials(text="This model was fine-tuned from org/A.", config={"config.json": {"base_model":"org/B"}})
    report = run(verify_client, parent_id="org/A")
    r, = report["relations"]
    assert r["verdict"] == "conflict" and len(r["evidence_ids"]) == 2
    assert not verify_client.get("/api/analysis/changes?snapshot_id=s").json()["items"]
    assert verify_client.get(f"/api/verifications/{first['run_id']}").json() == first
    review = verify_client.post(f"/api/relations/{r['relation_id']}/reviews", json={"decision":"confirmed"})
    assert review.status_code == 400


def test_refute_unknown_and_unaligned(verify_client, materials):
    materials(text="This model was not fine-tuned from org/A.")
    assert run(verify_client)["relations"][0]["verdict"] == "refute"
    materials(text="This model is based on org/A.")
    assert any(r["insufficient_reason"] == "ambiguous" for r in run(verify_client)["relations"])
    materials(text="This model was fine-tuned from org/B.", revision="another-snapshot")
    r, = run(verify_client, parent_id="org/B")["relations"]
    assert r["verdict"] == "support" and not r["version_aligned"] and not r["publishable"]
    assert not verify_client.get("/api/analysis/changes?snapshot_id=s").json()["items"]


def test_local_batch_discovers_models_without_candidates(verify_client, materials):
    materials(config={"adapter_config.json": {"base_model_name_or_path":"org/A","peft_type":"LORA"}})
    first = run_batch("s")
    assert first["scanned_models"] == 3 and first["created_candidates"] == 1
    assert run_batch("s")["created_evidence"] == 0
    saved = verify_client.get("/api/verifications?model_id=org/child&snapshot_id=s").json()
    assert saved["relations"][0]["relation_type"] == "adapter"


def test_disputed_declaration_stays_in_baseline(verify_client, materials, evidence_db):
    evidence_db.execute("""INSERT INTO relations(id,snapshot_id,parent_id,child_id,relation_type)
                           VALUES('existing','s','org/B','org/child','finetune')""")
    evidence_db.commit()
    materials(text="This model was fine-tuned from org/A.")
    report = run(verify_client, relation_id="existing")
    assert report["relations"][0]["verdict"] == "conflict"
    assert report["relations"][0]["graph_status"] == "declared"
    assert len(report["licenses"]) == 2
