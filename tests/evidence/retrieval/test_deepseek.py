"""No paid requests in tests. Exercise the real HTTP serialization and evidence gates."""
import json

import httpx
import pytest

from modules.evidence.retrieval import deepseek
from modules.evidence.verification.batch import run_batch


def check(client, **params):
    response = client.post("/api/verifications", json={
        "snapshot_id": "s", "model_id": "org/child", "online": False, **params,
    })
    response.raise_for_status()
    return response.json()


def test_assistance_requires_explicit_opt_in_and_config(verify_client, materials, monkeypatch):
    monkeypatch.setattr(deepseek.httpx, "post", lambda *a, **kw: pytest.fail("unexpected provider call"))
    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    materials(text="Our new checkpoint extends org/A.")
    assert not verify_client.get("/api/evidence/deepseek").json()["configured"]
    assert check(verify_client, use_llm=True)["llm"]["status"] == "not_configured"
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-private-value")
    assert "llm" not in check(verify_client)
    run_batch("s")
    materials(text="No relation here.")
    assert check(verify_client, use_llm=True)["llm"]["status"] == "no_excerpts"


def test_quotes_checked_against_child_only_and_never_auto_published(verify_client, materials, monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-private-value")
    quote = "We continued training from org/A."
    materials(text="Header\n" + quote + "\nAPI_KEY=do-not-send org/A", revision="old")
    materials(model="org/A", text="We trained on hidden/parent.")
    sent = []

    def post(url, **kwargs):
        assert url == "https://api.deepseek.com/chat/completions"
        assert not kwargs["follow_redirects"]
        sent.append(kwargs["json"])
        payload = {"source": 1, "parent": "org/A", "kind": "finetune", "quote": quote}
        hints = [payload, dict(payload, parent="org/B"), dict(payload, source=10),
                 dict(payload, quote="A made-up assertion about org/A."), payload]
        return httpx.Response(200, request=httpx.Request("POST", url), json={
            "choices": [{"message": {"content": json.dumps({"hints": hints})}}],
        })

    monkeypatch.setattr(deepseek.httpx, "post", post)
    result = check(verify_client, use_llm=True)
    assert len(sent) == 1
    assert all(secret not in json.dumps(sent) for secret in ["test-private-value", "do-not-send", "hidden/parent"])
    assert result["created_candidates"] == result["created_evidence"] == 0
    assert result["llm"]["rejected"] == 4
    hint, = result["llm"]["hints"]
    assert hint["locator"] == "L2" and hint["quote"] == quote and hint["revision"] == "old"
    assert not hint["version_aligned"]
    assert not verify_client.get("/api/analysis/changes?snapshot_id=s").json()["items"]
    saved = verify_client.get(f"/api/verifications/{result['run_id']}")
    assert saved.json()["llm"] == result["llm"]
    assert "test-private-value" not in saved.text


@pytest.mark.parametrize("failure", ["invalid_response", "http_error", "unavailable"])
def test_provider_failure_preserves_rule_results(verify_client, materials, monkeypatch, failure):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-private-value")
    materials(text="This model was fine-tuned from org/A.")

    def post(url, **kwargs):
        if failure == "unavailable":
            raise httpx.ReadTimeout("test-private-value")
        return httpx.Response(429 if failure == "http_error" else 200,
                              request=httpx.Request("POST", url), text="test-private-value")

    monkeypatch.setattr(deepseek.httpx, "post", post)
    result = check(verify_client, use_llm=True)
    assert result["llm"]["status"] == failure
    assert result["relations"][0]["graph_status"] == "confirmed"
    assert "test-private-value" not in json.dumps(result)
