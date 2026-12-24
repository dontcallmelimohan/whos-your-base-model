"""Read versioned local documents and pin each Hub repository lookup to one commit."""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from shared import config
from shared.errors import not_ready

HF_FILES = ("README.md", "config.json", "adapter_config.json", "mergekit_config.yml")
LICENSE_FILES = ("LICENSE", "LICENSE.md", "LICENSE.txt", "COPYING")
ID = re.compile(r"[\w][\w.-]*(?:/[\w][\w.-]*)?", re.ASCII)
MAX_BYTES = 2 * 1024 * 1024


@dataclass(frozen=True)
class SourceDocument:
    model_id: str
    source_type: str
    path: str
    text: str
    revision: str | None = None
    locator_prefix: str = ""


@dataclass(frozen=True)
class SourceFailure:
    model_id: str
    path: str
    reason: str
    detail: str | None = None


@dataclass
class SourceScan:
    documents: list[SourceDocument] = field(default_factory=list)
    checked: list[str] = field(default_factory=list)
    failures: list[SourceFailure] = field(default_factory=list)

    def extend(self, other):
        self.documents.extend(other.documents)
        self.checked.extend(other.checked)
        self.failures.extend(other.failures)


def load_local_cards(path: Path | None = None) -> list[dict]:
    target = path or config.fixtures_dir() / "model_cards.json"
    if not target.is_file():
        raise not_ready(f"Model-card index not found: {target.name}")
    return json.loads(target.read_text(encoding="utf-8"))["cards"]


def local_documents(card: dict) -> list[SourceDocument]:
    model = card["model_id"]
    revision = card.get("revision")
    docs = []
    if card.get("text"):
        docs.append(SourceDocument(model, "model_card_text", card.get("path", "README.md"),
                                   card["text"], revision))
    for path, value in (card.get("config") or {}).items():
        raw = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        docs.append(SourceDocument(model, "config", path, raw, revision))
    return docs


def collect_local_documents(model_ids: set[str] | None = None) -> SourceScan:
    scan = SourceScan()
    for card in load_local_cards():
        if model_ids is None or card["model_id"] in model_ids:
            docs = local_documents(card)
            scan.documents.extend(docs)
            scan.checked.extend(doc.path for doc in docs)
    return scan


def local_scan(conn, snapshot, model_id):
    scan = SourceScan()
    # Prefer the requested snapshot. Model Biome can supply separately versioned
    # documents for another baseline, but can never silently become that baseline.
    rows = conn.execute("""
        SELECT m.payload FROM verification_materials m JOIN snapshots s ON s.id=m.snapshot_id
        WHERE m.model_id=? AND (s.id=? OR s.source LIKE 'modelbiome:%')
        ORDER BY (s.id=?) DESC, s.id
    """, (model_id, snapshot["id"], snapshot["id"]))
    cards = [json.loads(row[0]) for row in rows]
    if snapshot["source"] == "fixtures/seed.json":
        cards.extend(dict(c, revision=c.get("revision") or snapshot["id"]) for c in load_local_cards()
                     if c["model_id"] == model_id)
    for card in cards:
        for doc in local_documents(card):
            if doc not in scan.documents:
                scan.documents.append(doc)
                scan.checked.append(doc.path)
    return scan, cards


def read_url(url):
    with urlopen(Request(url, headers={"User-Agent": "whos-your-base-model/1"}), timeout=8) as res:
        data = res.read(MAX_BYTES + 1)
        if len(data) > MAX_BYTES:
            raise ValueError("File exceeds 2 MiB.")
        return data.decode("utf-8-sig")


def _read(scan, model_id, url):
    scan.checked.append(url)
    try:
        return read_url(url)
    except HTTPError as exc:
        reason = {401: "access_denied", 403: "access_denied", 404: "not_found"}.get(exc.code, "unreachable")
        detail = f"HTTP {exc.code}"
    except (TimeoutError, URLError, OSError) as exc:
        reason = "timeout" if isinstance(getattr(exc, "reason", exc), TimeoutError) else "unreachable"
        detail = str(exc)
    except ValueError as exc:
        reason, detail = "unsupported", str(exc)
    scan.failures.append(SourceFailure(model_id, url, reason, detail))
    return None


def collect_hf_documents(model_id: str, files=HF_FILES, revision: str | None = None) -> SourceScan:
    scan = SourceScan()
    if not ID.fullmatch(model_id) or ".." in model_id:
        scan.failures.append(SourceFailure(model_id, "Hub", "unsupported", "Invalid repository ID."))
        return scan
    url = f"https://huggingface.co/api/models/{model_id}"
    if revision:
        url += f"/revision/{revision}"
    raw = _read(scan, model_id, url)
    if raw is None:
        return scan
    try:
        metadata = json.loads(raw)
        sha = metadata["sha"]
        if not re.fullmatch(r"[a-f0-9]{40}", sha):
            raise ValueError("Repository commit SHA is unavailable.")
        names = {entry["rfilename"] for entry in metadata["siblings"]}
    except (ValueError, TypeError, KeyError) as exc:
        scan.failures.append(SourceFailure(model_id, url, "unsupported", str(exc)))
        return scan
    for name in files:
        if name not in names:
            continue
        base = f"https://huggingface.co/{model_id}"
        body = _read(scan, model_id, f"{base}/resolve/{sha}/{name}")
        if body is not None:
            kind = "model_card_text" if name == "README.md" else "config"
            if name in LICENSE_FILES:
                kind = "license_file"
            scan.documents.append(SourceDocument(model_id, kind, f"{base}/blob/{sha}/{name}", body, sha))
    return scan
