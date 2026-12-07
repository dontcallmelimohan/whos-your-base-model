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
        verdict, reason = "conflict", "直接上游、关系类型或肯定与否在来源间不一致"
    elif negatives or (opposing and not own and kind != "merge"):
        verdict, reason = "refute", "原文明确否认该关系或指向另一直接上游"
    elif positives:
        verdict, reason = "support", "原文或配置明确给出直接上游和衍生方式"
        if unavailable:
            reason += "；部分来源未能读取，暂缓入图"
    else:
        verdict = "insufficient"
        reason_code = "unreachable" if unavailable else "ambiguous" if own or mentioned else "not_found"
        reason = {"unreachable": "来源未能读取", "ambiguous": "缺少独立且方向、类型明确的证据",
                  "not_found": "已查来源中未定位到直接上游证据"}[reason_code]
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
