"""Repository-scoped license statements, including their original spelling and location."""
import json
import re

import yaml
from .rules import metadata

from . import sources

FIELDS = ("license", "license_name", "license_link")


def declaration(fields, path, revision):
    return {**{key: fields[key] for key in FIELDS if fields.get(key)},
            "source_path": path, "revision": revision}


def file_fields(doc):
    spdx = re.search(r"(?im)^\s*SPDX-License-Identifier:\s*(.+?)\s*$", doc.text)
    title = next((s.strip(" #\t") for s in doc.text.splitlines() if s.strip()), "")
    if not title:
        return {}
    result = {"license_name": title[:200], "license_link": doc.path}
    if spdx:
        result["license"] = spdx[1]
    elif title.lower() == "mit license":
        result["license"] = "mit"
    elif title.lower() == "apache license" and "Version 2.0" in doc.text[:200]:
        result["license"] = "apache-2.0"
    return result


def get_licenses(conn, snapshot, model, cards, documents, fields, scan, online):
    rows = []
    rec = conn.execute("SELECT * FROM catalog_licenses WHERE snapshot_id=? AND model_id=?",
                       (snapshot["id"], model)).fetchone()
    if rec and any(rec[k] for k in FIELDS):
        rows.append(declaration(dict(rec), snapshot["source"] + "#cardData", snapshot["id"]))
    for card in cards:
        if card.get("license_fields"):
            rows.append(declaration(card["license_fields"], card.get("field_path", "model fields"),
                                    card.get("revision")))
    for doc, meta in zip(documents, fields):
        if any(meta.get(k) for k in FIELDS):
            rows.append(declaration(meta, doc.path, doc.revision))
    if not rows and online:
        already = any(d.path.startswith(f"https://huggingface.co/{model}/blob/") for d in documents)
        files = sources.LICENSE_FILES if already else ("README.md", *sources.LICENSE_FILES)
        revision = next((d.revision for d in documents if d.path.startswith(f"https://huggingface.co/{model}/blob/")), None)
        extra = sources.collect_hf_documents(model, files, revision)
        scan.extend(extra)
        for doc in extra.documents:
            try:
                values = file_fields(doc) if doc.source_type == "license_file" else metadata(doc)
            except (ValueError, yaml.YAMLError) as exc:
                scan.failures.append(sources.SourceFailure(model, doc.path, "unsupported", str(exc)))
                continue
            if any(values.get(k) for k in FIELDS):
                rows.append(declaration(values, doc.path, doc.revision))
    def normalized(value):
        if isinstance(value, str) and value.startswith("["):
            try:
                value = json.loads(value)
            except ValueError:
                pass
        values = value if isinstance(value, list) else [value]
        return tuple(sorted(str(v).strip().casefold() for v in values))
    def link_target(row):
        link = row.get("license_link")
        return link.rsplit("/", 1)[-1] if isinstance(link, str) and link.startswith(
            f"https://huggingface.co/{model}/") else link
    conflict = len({str(link_target(r)) for r in rows if r.get("license_link")}) > 1 or any(len({normalized(r[k]) for r in rows if r.get(k)}) > 1
                   for k in ("license", "license_name"))
    seen = bool(documents or rec or cards or any("api/models/" in p for p in scan.checked))
    inaccessible = any(f.reason != "not_found" or "/api/models/" in f.path for f in scan.failures)
    status = "conflict" if conflict else "declared" if rows else (
        "unreadable" if inaccessible or not seen else "undeclared")
    return {"model_id": model, "status": status, "declarations": rows}
