"""Monthly cumulative unique descendants of explicitly enumerated root checkpoints."""
import json
from collections import Counter
from datetime import date

from shared import config, graph_read

FAMILIES = {
    "Qwen2.5": ["Qwen/Qwen2.5-7B", "Qwen/Qwen2.5-14B", "Qwen/Qwen2.5-32B", "Qwen/Qwen2.5-72B"],
    "Llama 3.1": ["meta-llama/Llama-3.1-8B", "meta-llama/Llama-3.1-70B", "meta-llama/Llama-3.1-405B"],
    "Mistral 7B": ["mistralai/Mistral-7B-v0.1", "mistralai/Mistral-7B-v0.2", "mistralai/Mistral-7B-v0.3"],
}

# UNION (not UNION ALL) visits each ID once, also in a cycle or a diamond.
REACHABLE = """
    WITH RECURSIVE roots(id) AS (SELECT value FROM json_each(?)),
    reach(id) AS (
        SELECT id FROM roots UNION
        SELECT r.child_id FROM reach CROSS JOIN relations r INDEXED BY idx_rel_parent ON r.parent_id=reach.id
        WHERE r.snapshot_id=? AND {view}
    )
"""


def months_between(first, last):
    year, month = map(int, first.split("-"))
    while (label := f"{year:04d}-{month:02d}") <= last:
        yield label
        year, month = (year + 1, 1) if month == 12 else (year, month + 1)


def build_families(conn, snapshot, view):
    sid, end = snapshot["id"], snapshot["snapshot_date"][:7]
    families = []
    first = end
    cte = REACHABLE.format(view=graph_read.view_filter(view, "r"))
    for name, roots in FAMILIES.items():
        params = (json.dumps(roots), sid, sid)
        monthly = Counter()
        missing = future = 0
        for (created,) in conn.execute(cte + """
            SELECT m.created FROM reach LEFT JOIN models m ON m.snapshot_id=? AND m.model_id=reach.id
            WHERE reach.id NOT IN roots""", params):
            try:
                day = date.fromisoformat((created or "")[:10]).isoformat()
            except ValueError:
                missing += 1
                continue
            if day > snapshot["snapshot_date"]:
                future += 1
                continue
            monthly[day[:7]] += 1
        counts = dict.fromkeys(config.RELATION_TYPES, 0)
        for kind, n in conn.execute(cte + f"""
            SELECT r.relation_type, count(*) FROM reach CROSS JOIN relations r INDEXED BY idx_rel_parent ON r.parent_id=reach.id
            WHERE r.snapshot_id=? AND {graph_read.view_filter(view, "r")} AND r.child_id NOT IN roots
            GROUP BY r.relation_type""", params):
            counts[kind if kind in counts else "unknown"] += n
        families.append(dict(name=name, roots=roots, missing_dates=missing, future_dates=future,
                             descendants=sum(monthly.values()) + missing + future, monthly=monthly, types=counts))
        first = min(first, min(monthly, default=end))
    months = list(months_between(first, end))
    for family in families:
        monthly = family.pop("monthly")
        total = 0
        family["cumulative"] = []
        for month in months:
            total += monthly[month]
            family["cumulative"].append(total)
    observations = []
    ranked = sorted(families, key=lambda f: -f["cumulative"][-1])
    if ranked[0]["cumulative"][-1]:
        a, b = ranked[:2]
        observations.append(f"From {first} to {end}, {a['name']} had {a['cumulative'][-1]:,} dated "
                            f"descendants and {b['name']} had {b['cumulative'][-1]:,}.")
        counts = a["cumulative"]
        peak = max(range(len(counts)), key=lambda i: counts[i] - (counts[i-1] if i else 0))
        gain = counts[peak] - (counts[peak-1] if peak else 0)
        observations.append(f"{a['name']} reached its largest monthly increase in {months[peak]}, "
                            f"with {gain:,} new descendants.")
    return dict(snapshot_id=sid, view=view, scope_note=graph_read.snapshot_scope_note(snapshot["scope_note"]),
                model_count=graph_read.count_models(conn, sid), months=months, families=families,
                observations=observations)
