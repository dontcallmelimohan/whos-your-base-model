"""Recount the panel from original lists with Python sets, without the platform edge SQL."""
import argparse
from collections import defaultdict
import json
from pathlib import Path
import re

import duckdb

from scripts.study_ecosystem import OUTPUT, SAMPLE_LIMITS, WEEKLY_HASH, verify
from shared import config

REPO = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*/[A-Za-z0-9_][A-Za-z0-9_.-]*")


def direct_parents(structured, tags):
    result = defaultdict(set)
    for entry in (structured or {}).get("models") or []:
        result[entry["id"]].add(structured.get("relation"))
    primary = set(result)
    for tag in tags or []:
        parts = tag.split(":")
        if parts[0] != "base_model" or len(parts) not in (2, 3) or not all(parts):
            continue
        if parts[-1] not in primary:
            result[parts[-1]].add(parts[1] if len(parts) == 3 else "unknown")
    return result


def check(archive, report):
    verify(archive, WEEKLY_HASH)
    names = {name: group for group, members in report["panel"].items() for name in members}
    years = defaultdict(lambda: defaultdict(set))
    eligible = defaultdict(set)
    by_group = defaultdict(set)
    with duckdb.connect(config={"threads": 4, "memory_limit": "2GB"}) as db:
        db.execute("SET TimeZone='UTC'")
        db.read_parquet(str(archive)).create_view("data")
        cursor = db.execute("""
            WITH ranked AS (
              SELECT id,createdAt::DATE AS created,pipeline_tag,baseModels,
                     list_filter(tags,t->starts_with(t,'base_model:')) AS declared,
                     row_number() OVER (ORDER BY downloads DESC NULLS LAST,id) AS position_n
              FROM data
              WHERE regexp_full_match(id,'[A-Za-z0-9_][A-Za-z0-9_.-]*(/[A-Za-z0-9_][A-Za-z0-9_.-]*)?')
                AND NOT regexp_matches(id,'(^|/)(hf_|sk-|ghp_)')
            )
            SELECT * FROM ranked WHERE created BETWEEN '2024-01-01' AND '2026-10-31'
              AND month(created)<=10 AND contains(id,'/')
              AND (len(baseModels.models)>0 OR len(declared)>0)
        """)
        while batch := cursor.fetchmany(4096):
            for child, created, task, base, tags, pos in batch:
                publisher = child.split("/")[0]
                for parent, kinds in direct_parents(base, tags).items():
                    if not parent or not REPO.fullmatch(parent) or re.search(r"(^|/)(hf_|sk-|ghp_)", parent):
                        continue
                    org = parent.split("/")[0]
                    if org.lower() == publisher.lower():
                        continue
                    for limit in SAMPLE_LIMITS:
                        if limit and pos > limit:
                            continue
                        for text in ((True, False) if task == "text-generation" else (False,)):
                            key = limit, text, created.year
                            eligible[key].add(child)
                            if org not in names:
                                continue
                            group = names[org]
                            rows = years[key, group]
                            rows["children"].add(child)
                            rows["publishers"].add(publisher)
                            by_group[key, group, org].add(child)
                            if org not in ("Qwen", "meta-llama"):
                                rows["without_anchor"].add(child)
                            for kind in kinds:
                                rows[kind].add(child)
    checked = 0
    for sample in report["results"]:
        for row in sample["rows"]:
            key = sample["limit"], sample["text"], row["yr"]
            actual = years[key, row["panel"]]
            for field in ("children", "publishers", "quantized", "adapter", "finetune", "without_anchor"):
                if len(actual[field]) != row[field]:
                    raise ValueError((key, row["panel"], field, len(actual[field]), row[field]))
                checked += 1
        for row in sample["coverage"]:
            key = sample["limit"], sample["text"], row["yr"]
            a, b = (years[key, panel]["children"] for panel in ("CN", "US"))
            if (len(eligible[key]), len(a | b), len(a & b)) != (row["eligible"], row["matched"], row["shared"]):
                raise ValueError(("coverage", key))
            checked += 3
        for row in sample["overlap"]:
            key = sample["limit"], sample["text"], row["yr"]
            a, b = (years[key, panel]["publishers"] for panel in ("CN", "US"))
            if (len(a | b), len(a & b)) != (row["unique_publishers"], row["both"]):
                raise ValueError(("overlap", key))
            checked += 2
    print(f"Verified {checked} aggregate values")
    for year in (2024, 2025, 2026):
        for panel, orgs in report["panel"].items():
            groups = {org: by_group[(0, True, year), panel, org] for org in orgs}
            biggest = max(groups, key=lambda name: len(groups[name]))
            del groups[biggest]
            print(year, panel, "excluding", biggest, len(set.union(*groups.values())))


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=config.hubstats_parquet_path())
    args = parser.parse_args()
    check(args.archive, json.loads(OUTPUT.read_text(encoding="utf-8")))
