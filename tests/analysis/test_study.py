import json
from contextlib import closing

import duckdb

from modules.analysis.service import build_analysis, build_diff
from scripts.study_ecosystem import OUTPUT, cohort
from shared.db import connect, init_database


def test_overlapping_panels_keep_unique_children_and_multiple_types():
    with duckdb.connect() as db:
        db.execute("""CREATE TABLE links AS SELECT * FROM (VALUES
            ('a/x','a',2026,'Qwen','CN','finetune',2,'text-generation'),
            ('a/x','a',2026,'Qwen','CN','quantized',2,'text-generation'),
            ('a/x','a',2026,'google','US','merge',2,'text-generation'),
            ('b/y','b',2026,'deepseek-ai','CN','adapter',3,'text-generation'),
            ('a/z','a',2026,'other',NULL,'merge',4,'text-generation'),
            ('b/img','b',2026,'meta-llama','US','adapter',6,'image')
        ) t(child_id,publisher,yr,org,panel,relation_type,rank_n,task)""")
        result = cohort(db, 0, True)
        assert result["coverage"] == [dict(yr=2026, eligible=3, matched=2, shared=1)]
        assert result["overlap"] == [dict(yr=2026, unique_publishers=2, both=1)]
        cn, us = result["rows"]
        assert cn["children"] == cn["publishers"] == 2
        assert cn["finetune"] == cn["quantized"] == cn["without_anchor"] == 1
        assert us["children"] == 1
        assert cohort(db, 2, True)["coverage"][0]["matched"] == 1
        assert cohort(db, 0, False)["coverage"][0]["matched"] == 3


def test_shipped_study_counts_reconcile():
    study = json.loads(OUTPUT.read_text(encoding="utf-8"))
    assert {(d["limit"], d["text"]) for d in study["results"]} == {
        (limit, text) for limit in (0, 20_000, 500_000, 1_000_000) for text in (True, False)}
    for sample in study["results"]:
        for coverage, overlap in zip(sample["coverage"], sample["overlap"], strict=True):
            rows = [r for r in sample["rows"] if r["yr"] == coverage["yr"]]
            assert [r["panel"] for r in rows] == ["CN", "US"]
            assert sum(r["children"] for r in rows) == coverage["matched"] + coverage["shared"]
            assert sum(r["publishers"] for r in rows) == overlap["unique_publishers"] + overlap["both"]


def test_fast_diff_matches_graph_for_second_type_and_new_parents(monkeypatch, tmp_path):
    monkeypatch.setenv("PLATFORM_DB", str(tmp_path / "delta.db"))
    init_database()
    with closing(connect()) as db, db:
        db.execute("INSERT INTO snapshots(id,source,snapshot_date,rule_version) VALUES('s','s','2026-11-11','v')")
        db.executemany("INSERT INTO models(snapshot_id,model_id) VALUES('s',?)", [('a',), ('b',), ('c',)])
        db.executemany("""INSERT INTO relations(id,snapshot_id,parent_id,child_id,relation_type,
                        is_baseline,origin,status) VALUES(?,'s',?,?,?,?,?,'confirmed')""", [
            ("1", "a", "b", "finetune", 1, "declared"),
            ("2", "a", "b", "merge", 0, "candidate"),
            ("3", "c", "b", "merge", 0, "candidate"),
            ("4", "c", "b", "adapter", 0, "candidate"),
        ])
        diff = build_diff(db, "s")
        assert diff.metrics["unique_pair_count"].delta == 1
        assert diff.metrics["edge_count"].delta == 3
        for view in ("declared", "completed"):
            full = build_analysis(db, "s", view)
            assert full.concentration.top10_share == 1
            values = {**full.metrics.model_dump(), **full.concentration.model_dump()}
            for name, metric in diff.metrics.items():
                assert getattr(metric, view) == values[name]
