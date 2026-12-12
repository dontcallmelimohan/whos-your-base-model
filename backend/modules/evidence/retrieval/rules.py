"""Conservative direct-parent claims. A mention can be returned without being publishable."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass

import yaml

from .sources import ID, SourceDocument

RULE_VERSION = "direct-parent-v1"
TYPES = {"finetune", "adapter", "quantized", "merge"}
REPO = r"[\w][\w.-]*/[\w][\w.-]*"
# Prefer the actual destination of a Markdown link, including nested brackets in its label.
TARGET = re.compile(rf"(?:\[[^\n]*?\]\(https://huggingface\.co/(?P<link>{REPO})/?\)|"
                    rf"(?:https://huggingface\.co/)?(?P<plain>{REPO})(?![/\w.-]))", re.ASCII)
MARKERS = re.compile(r"(?P<finetune>fine[- ]?tuned\s+from)|(?P<adapter>(?:lora\s+)?adapter\s+for)|"
                     r"(?P<quantized>quanti[sz](?:ed\s+from|ation\s+of))|"
                     r"(?P<merge>merge(?:d\s+from|\s+of))|(?P<unknown>based\s+on)", re.I)
SUBJECT = re.compile(
    r"(?:(?:this|the|our)\s+(?:model|adapter|checkpoint)|it)"
    r"(?:\s+(?:is|was|has|been|a|an|not|never|directly|originally|itself))*", re.I)
TRAINED = re.compile(r"this model was trained to generate [^,;:]+,?", re.I)
RESERVED = {"datasets", "spaces", "docs", "collections", "api"}
NEGATION = re.compile(r"\b(?:not|never|isn't|wasn't)\b", re.I)


def stable_id(prefix, *parts):
    return prefix + "_" + hashlib.sha1("|".join(parts).encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Claim:
    parent: str
    kind: str
    polarity: str
    rule: str
    doc: SourceDocument
    locator: str
    quote: str

    def as_evidence(self, sid, rel):
        ev = stable_id("ev", sid, rel, self.rule, self.doc.path, self.locator,
                       self.doc.revision or "", self.quote)
        return dict(id=ev, relation_id=rel, source_type=self.doc.source_type,
                    source_path=self.doc.path, locator=self.locator, quote=self.quote,
                    revision=self.doc.revision, rule_id=self.rule, polarity=self.polarity)


def metadata(doc):
    if doc.source_type == "config":
        obj = yaml.safe_load(doc.text)
    elif doc.text.startswith("---"):
        lines = doc.text.splitlines()
        try:
            end = lines.index("---", 1)
        except ValueError:
            raise ValueError("Model-card YAML is unterminated.")
        obj = yaml.safe_load("\n".join(lines[1:end]))
    else:
        obj = {}
    if obj is not None and not isinstance(obj, dict):
        raise ValueError("The metadata must be a mapping.")
    return obj or {}


def field_claims(doc, fields):
    kind = fields.get("base_model_relation", fields.get("base_model_relationship"))
    kind = kind if isinstance(kind, str) and kind in TYPES else "unknown"
    parents = fields.get("base_model")
    tags = fields.get("tags")
    if kind == "unknown" and isinstance(tags, list) and "merge" in tags and isinstance(parents, list) and len(parents) > 1:
        kind = "merge"
    entries = [(key, fields[key], kind) for key in ("base_model", "baseModels") if key in fields]
    if "base_model_name_or_path" in fields:
        adapter = "adapter_config.json" == doc.path.split("/")[-1] or "peft_type" in fields
        entries.append(("base_model_name_or_path", fields["base_model_name_or_path"],
                        "adapter" if adapter else "unknown"))
    if "merge_method" in fields and isinstance(fields.get("models"), list):
        entries.append(("models", [m.get("model") for m in fields["models"] if isinstance(m, dict)], "merge"))
    for key, value, typ in entries:
        parents = value if isinstance(value, list) else [value]
        for parent in parents:
            if isinstance(parent, str) and ID.fullmatch(parent) and parent != doc.model_id:
                yield Claim(parent, typ, "positive" if typ != "unknown" else "ambiguous",
                            "field_" + key, doc, key, json.dumps(parent, ensure_ascii=False))


def claims_from(doc, fields):
    if doc.source_type == "license_file":
        return
    meta_doc = doc
    if doc.source_type == "model_card_text":
        meta_doc = SourceDocument(doc.model_id, "model_card_yaml", doc.path, doc.text, doc.revision)
    yield from field_claims(meta_doc, fields)
    if doc.source_type != "model_card_text":
        return
    fence = None
    front = doc.text.startswith("---")
    for number, line in enumerate(doc.text.splitlines(), 1):
        stripped = line.strip()
        if front:
            if number > 1 and stripped == "---":
                front = False
            continue
        if stripped.startswith(("\x60\x60\x60", "~~~")):
            marker = stripped[:3]
            if fence in (None, marker):
                fence = None if fence else marker
            continue
        if fence or stripped.startswith((">", "<!--")):
            continue
        for sentence in re.split(r"(?<=[.!?])\s+", stripped):
            for match in MARKERS.finditer(sentence):
                typ = match.lastgroup
                prefix = sentence[:match.start()].strip(" -*#:")
                # A foreign subject can describe a referenced model or an example.
                own = (not prefix or SUBJECT.fullmatch(prefix) or TRAINED.fullmatch(prefix)
                       or prefix.lower() in ("we", "a", "an") or prefix.lower() == doc.model_id.lower())
                if not own:
                    continue
                negative = bool(NEGATION.search(prefix))
                tail = sentence[match.end():].lstrip(" :*\x60")
                while target := TARGET.match(tail):
                    parent = (target["link"] or target["plain"]).rstrip(".")
                    if parent != doc.model_id and parent.partition("/")[0] not in RESERVED:
                        polarity = "negative" if negative else "positive"
                        qualifier = tail[target.end():].lstrip(" ,")
                        uncertain = re.match(r"(?:or|possibly|maybe|if)\b", qualifier, re.I)
                        multiple_untyped = typ != "merge" and re.match(r"and\s+" + REPO, qualifier)
                        if typ == "unknown" or uncertain or multiple_untyped:
                            polarity = "ambiguous"
                        # Keep the exact passage containing the claim.
                        start = max(0, sentence.find(tail) + target.end() - 400)
                        yield Claim(parent, typ, polarity, "text_" + typ, doc, f"L{number}",
                                    sentence[start:start + 400])
                    sep = re.match(r"(?:\s*,\s*(?:and\s+)?|\s+and\s+)", tail[target.end():])
                    if typ != "merge" or not sep:
                        break
                    tail = tail[target.end() + sep.end():]
