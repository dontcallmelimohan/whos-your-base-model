"""Read-only evidence and license query. Run directly with python -m ...pipeline."""
import argparse
import json
from dataclasses import asdict

import yaml

from shared import graph_read
from shared.db import connect
from shared.errors import not_found, invalid
from . import deepseek, sources
from .licenses import get_licenses
from .rules import Claim, RULE_VERSION, claims_from, metadata, stable_id
from ..verification.judge import judge


def parse(scan):
    fields = []
    claims = []
    for doc in scan.documents:
        try:
            obj = metadata(doc)
        except (ValueError, yaml.YAMLError) as exc:
            scan.failures.append(sources.SourceFailure(doc.model_id, doc.path, "unsupported", str(exc)))
            obj = {}
        fields.append(obj)
        claims.extend(claims_from(doc, obj))
    return fields, claims


def retrieve(conn, snapshot_id, model_id, parent_id=None, online=False, use_llm=False):
    snapshot = graph_read.get_snapshot(conn, snapshot_id)
    sid = snapshot["id"]
    in_snapshot = graph_read.get_model(conn, sid, model_id) is not None
    if not in_snapshot and not online:
        raise not_found(f"Model not found in this snapshot: {model_id}")
    if parent_id == model_id:
        raise invalid("Parent and child models must differ.")
    declared = graph_read.neighbours(conn, sid, [model_id], "upstream")
    scan, cards = sources.local_scan(conn, snapshot, model_id)
    fields, claims = parse(scan)
    if online and not any(c.polarity in ("positive", "negative") for c in claims):
        extra = sources.collect_hf_documents(model_id)
        new_fields, more = parse(extra)
        fields.extend(new_fields)
        claims.extend(more)
        scan.extend(extra)

    keys = {(r["parent_id"], r["relation_type"]): r["id"] for r in declared}
    for row in declared:
        parent, kind = row["parent_id"], row["relation_type"]
        field = row["source_field"] or "parent_model"
        doc = sources.SourceDocument(model_id, "model_field", snapshot["source"], parent, sid)
        claims.insert(0, Claim(parent, kind, "declared", "baseline", doc, field, parent))
    scan.checked.insert(0, snapshot["source"] + "#parent fields")
    # Include previously discovered candidates to revoke a stale publication on recheck.
    for row in conn.execute("SELECT * FROM relations WHERE snapshot_id=? AND child_id=? AND is_baseline=0",
                            (sid, model_id)):
        keys[row["parent_id"], row["relation_type"]] = row["id"]
    def relation(parent, kind):
        return keys.setdefault((parent, kind), stable_id("rel", sid, parent, model_id, kind))

    typed = {}
    for c in claims:
        if c.kind != "unknown":
            typed.setdefault(c.parent, set()).add(c.kind)
    def claim_relation(c):
        known = typed.get(c.parent, set())
        if c.kind == "unknown" and (c.parent, "unknown") not in keys and len(known) == 1:
            return relation(c.parent, next(iter(known)))
        return relation(c.parent, c.kind)
    evidence = [c.as_evidence(sid, claim_relation(c)) for c in claims]
    if parent_id and not any(parent == parent_id for parent, _ in keys):
        relation(parent_id, next((c.kind for c in claims if c.polarity == "positive"), "unknown"))
    revisions = {sid}
    if snapshot["source"].startswith("modelbiome:"):
        revisions.add(snapshot["source"])
    for item in evidence:
        item["version_aligned"] = item["revision"] in revisions
    unavailable = any(f.reason != "not_found" or "/api/models/" in f.path for f in scan.failures)
    if not scan.documents and not online:
        unavailable = True
        scan.failures.append(sources.SourceFailure(model_id, "README.md / config", "not_found",
                                                  "No local model-card text or configuration."))
    results = []
    for (parent, kind), rel in sorted(keys.items()):
        mentioned = any(parent in d.text for d in scan.documents)
        decision = judge(parent, kind, claims, evidence, revisions.__contains__, unavailable, mentioned)
        if not in_snapshot:
            decision.update(publishable=False, publication_evidence_ids=[])
        results.append(dict(relation_id=rel, child_id=model_id, **decision))
    upstream = {r["parent_id"] for r in declared}
    upstream.update(r["parent_id"] for r in results if r["verdict"] == "support")
    docs = list(scan.documents)
    licenses = [get_licenses(conn, snapshot, model_id, cards, docs, fields, scan, online)]
    for model in sorted(upstream):
        sub, materials = sources.local_scan(conn, snapshot, model)
        meta, _ = parse(sub)
        licenses.append(get_licenses(conn, snapshot, model, materials, list(sub.documents), meta, sub, online))
        scan.extend(sub)
    filtered = [r for r in results if not parent_id or r["parent_id"] == parent_id]
    reason = None
    if not filtered:
        ambiguous = any("based on" in d.text.lower() or "built on" in d.text.lower() for d in docs)
        reason = "unreachable" if unavailable else "ambiguous" if ambiguous else "not_found"
    result = dict(snapshot_id=sid, model_id=model_id, in_snapshot=in_snapshot, parent_id=parent_id, rule_version=RULE_VERSION,
                checked=list(dict.fromkeys(scan.checked)), failures=[asdict(f) for f in scan.failures],
                relations=filtered, evidence=list({e["id"]: e for e in evidence}.values()),
                licenses=licenses, insufficient_reason=reason, parent_fields=[
                    {"fields": c["parent_fields"], "revision": c.get("revision")} for c in cards
                    if "parent_fields" in c])
    if use_llm:
        # Only child documents, never the license lookups appended to scan later.
        result["llm"] = deepseek.suggest(model_id, docs, revisions, parent_id)
    return result


def main():
    parser = argparse.ArgumentParser(description="查询证据与许可证")
    parser.add_argument("model")
    parser.add_argument("--snapshot")
    parser.add_argument("--parent")
    parser.add_argument("--online", action="store_true")
    parser.add_argument("--deepseek", action="store_true", help="Send selected excerpts to DeepSeek once")
    args = parser.parse_args()
    conn = connect()
    try:
        print(json.dumps(retrieve(conn, args.snapshot, args.model, args.parent, args.online, args.deepseek),
                         ensure_ascii=False, indent=2))
    finally:
        conn.close()


if __name__ == "__main__":
    main()
