import json
from urllib.error import HTTPError

import pytest

from modules.evidence.retrieval import sources
from modules.evidence.retrieval.pipeline import retrieve
from modules.evidence.retrieval.rules import claims_from, metadata


def test_remote_files_share_an_immutable_revision(monkeypatch):
    sha = "b" * 40
    calls = []
    def read(url):
        calls.append(url)
        if "/api/models/" in url:
            return json.dumps({"sha": sha, "siblings": [{"rfilename": name} for name in
                              ("README.md", "adapter_config.json", "weights.bin")]})
        return "{}"
    monkeypatch.setattr(sources, "read_url", read)
    scan = sources.collect_hf_documents("org/child")
    assert len(scan.documents) == 2
    assert all(d.revision == sha and f"/blob/{sha}/" in d.path for d in scan.documents)
    assert all(f"/resolve/{sha}/" in path for path in calls[1:])


@pytest.mark.parametrize("status,reason", [(401, "access_denied"), (403, "access_denied"), (404, "not_found"),
                                         (503, "unreachable")])
def test_hub_errors_are_auditable(status, reason, evidence_db, monkeypatch):
    def fail(url):
        raise HTTPError(url, status, "failed", {}, None)
    monkeypatch.setattr(sources, "read_url", fail)
    model = "stabilityai/stable-video-diffusion-img2vid-xt"
    report = retrieve(evidence_db, "s", model, online=True)
    assert not report["in_snapshot"]
    assert report["insufficient_reason"] == "unreachable"
    assert report["failures"][0]["reason"] == reason
    assert report["licenses"][0]["status"] == "unreadable"


def test_timeout(monkeypatch):
    def fail(_):
        raise TimeoutError()
    monkeypatch.setattr(sources, "read_url", fail)
    assert sources.collect_hf_documents("org/child").failures[0].reason == "timeout"


@pytest.mark.parametrize("line", [
    "Another model was fine-tuned from org/A.",
    "This model uses a tokenizer fine-tuned from org/A.",
    "See https://huggingface.co/org/A and our benchmarks.",
    "This model was fine-tuned from https://huggingface.co/datasets/org/data.",
    "This model was fine-tuned from https://huggingface.co/org/A/blob/main/config.json.",
])
def test_foreign_subjects_and_non_repository_links(line):
    doc = sources.SourceDocument("org/child", "model_card_text", "README.md", line, "s")
    assert not list(claims_from(doc, metadata(doc)))


def test_multiple_licenses_and_missing_vs_unreadable(evidence_db, materials):
    materials(text="---\nlicense: apache-2.0\nlicense_name: Apache License 2.0\nlicense_link: LICENSE\n---\n"
                   "This model is a merge of org/A and org/B.")
    evidence_db.execute("INSERT INTO catalog_licenses VALUES('s','org/child','mit',NULL,NULL)")
    evidence_db.commit()
    materials("org/A", text="A model without a license declaration.")
    report = retrieve(evidence_db, "s", "org/child")
    assert [(r["model_id"], r["status"]) for r in report["licenses"]] == [
        ("org/child", "conflict"), ("org/A", "undeclared"), ("org/B", "unreadable")]
    statement = report["licenses"][0]["declarations"][1]
    assert statement["license_name"] == "Apache License 2.0" and statement["license_link"] == "LICENSE"
    assert statement["revision"] == "s"


def test_license_file_is_read_at_pinned_commit(evidence_db, materials, monkeypatch):
    materials(text="This model was fine-tuned from org/A.")
    sha = "a" * 40
    def read(url):
        if "/api/models/" in url:
            return json.dumps({"sha": sha, "siblings": [{"rfilename": "LICENSE"}]})
        assert sha in url
        return "MIT License\n\nCopyright..."
    monkeypatch.setattr(sources, "read_url", read)
    report = retrieve(evidence_db, "s", "org/child", online=True)
    for repo in report["licenses"]:
        assert repo["status"] == "declared"
        assert repo["declarations"][0]["license"] == "mit"
        assert repo["declarations"][0]["revision"] == sha
