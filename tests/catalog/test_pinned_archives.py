import hashlib

import pytest

from scripts import seed_verification as seed


def test_weekly_and_hubstats_use_separate_version_identifiers(tmp_path, monkeypatch):
    monkeypatch.setattr(seed, "WEEKLY_HASH", hashlib.sha256(b"weekly").hexdigest())
    monkeypatch.setattr(seed, "HUB_HASH", hashlib.sha256(b"hubstats").hexdigest())
    calls = []

    def importer(limit, **kwargs):
        calls.append((limit, kwargs))
        return {"snapshot_id": "loaded"}

    monkeypatch.setattr(seed, "import_hubstats", importer)
    path = tmp_path / "models.parquet"
    path.write_bytes(b"weekly")
    assert seed.load_pinned(path, 500000) == "loaded"
    assert calls[0][0] == 500000
    assert calls[0][1]["revision"] is None
    assert calls[0][1]["expected_hash"] == seed.WEEKLY_HASH
    path.write_bytes(b"hubstats")
    assert seed.load_pinned(path, 20000) == "loaded"
    assert calls[1][1]["revision"] == seed.HUB_REV
    with pytest.raises(ValueError):
        seed.load_pinned(path, 20000, weekly=True)
    path.write_bytes(b"unknown")
    with pytest.raises(ValueError):
        seed.load_pinned(path, 20000)
    assert len(calls) == 2
