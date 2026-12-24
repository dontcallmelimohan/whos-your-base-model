"""Decide against all sources for the child, even for a single-edge request."""
from modules.evidence.retrieval.rules import RULE_VERSION


def judge(parent, kind, claims, evidence, aligned, unavailable=False, mentioned=False):
    own = [i for i, c in enumerate(claims) if c.parent == parent and c.kind in (kind, "unknown")]
    positives = [i for i in own if claims[i].polarity == "positive"]
    negatives = [i for i in own if claims[i].polarity == "negative"]
    declared = [i for i in own if claims[i].polarity == "declared"]
    # Merge explicitly permits multiple parents. A singular config or incompatible
    # typed declaration must be reconciled before adding a different parent.
    opposing = []
    for i, c in enumerate(claims):
        if c.polarity not in ("positive", "declared", "ambiguous"):
            continue
        if c.parent == parent and c.kind not in (kind, "unknown") and kind != "unknown":
            opposing.append(i)
        elif c.parent != parent and not (kind == "merge" and c.kind in ("merge", "unknown")):
            if c.doc.source_type in ("model_field", "config", "model_card_yaml") or c.polarity == "positive":
                opposing.append(i)

    reason_code = None
    if ((positives or declared) and opposing) or ((positives or declared) and negatives):
        verdict, reason = "conflict", "Sources disagree on the direct parent, relation type, or whether the relation holds."
    elif negatives or (opposing and not own and kind != "merge"):
        verdict, reason = "refute", "A source explicitly refutes the relation or identifies a different direct parent."
    elif positives:
        verdict, reason = "support", "A source explicitly identifies the direct parent and relation type."
        if unavailable:
            reason += " Some sources were unavailable, so the edge was excluded."
    else:
        verdict = "insufficient"
        reason_code = "unreachable" if unavailable else "ambiguous" if own or mentioned else "not_found"
        reason = {"unreachable": "A source could not be read.", "ambiguous": "No independent evidence establishes the direction and relation type.",
                  "not_found": "The inspected sources contain no direct-parent evidence."}[reason_code]
    selected = sorted(set(own + (opposing if verdict in ("conflict", "refute") else [])))
    aligned_positive = [i for i in positives if aligned(claims[i].doc.revision)]
    version_aligned = bool(aligned_positive) if positives else (
        bool(selected) and all(aligned(claims[i].doc.revision) for i in selected))
    publishable = verdict == "support" and version_aligned and not unavailable
    return dict(parent_id=parent, relation_type=kind, verdict=verdict, reason=reason,
                insufficient_reason=reason_code, version_aligned=version_aligned,
                rule_version=RULE_VERSION, rule_id=claims[positives[0]].rule if positives else None,
                evidence_ids=[evidence[i]["id"] for i in selected], publishable=publishable,
                publication_evidence_ids=[evidence[i]["id"] for i in aligned_positive] if publishable else [])
