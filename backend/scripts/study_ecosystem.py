"""Rebuild the fixed study, independently of the user's active SQLite database."""
import argparse
import hashlib
import json
from pathlib import Path

import duckdb

from modules.catalog.hubstats_data import prepare_lineage
from scripts.seed_verification import WEEKLY_HASH, WEEKLY_URL, fetch_if_missing
from shared import config

PANEL = {
    "CN": ["Qwen", "deepseek-ai", "MiniMaxAI", "openbmb"],
    "US": ["meta-llama", "google", "microsoft", "openai"],
}
ANNOTATION_SHA = "fff34c988091632d63afc95346e7489e0115af6a"
ANNOTATION_URL = ("https://huggingface.co/datasets/mmpr/open_model_evolution_data/resolve/"
                  f"{ANNOTATION_SHA}/all_downloads_with_annotations.parquet")
ANNOTATION_HASH = "4e12b9c1d2bc7efed5270c282b6199fc885549776de5e120dcb5740a43d6ebd8"
OUTPUT = config.PLATFORM_DIR / "frontend/src/modules/analysis/study.json"
SAMPLE_LIMITS = (0, 1_000_000, 500_000, 20_000)  # 0 is the full archive.


def verify(path, digest):
    with path.open("rb") as stream:
        if hashlib.file_digest(stream, "sha256").hexdigest() != digest:
            raise ValueError(f"Unexpected archive version: {path.name}")


def check_panel(db, path):
    db.read_parquet(str(path)).create_view("labels")
    for group, names in PANEL.items():
        expected = "China" if group == "CN" else "United States of America"
        for name in names:
            # Llama's official Meta account is absent. Check the Meta company label separately.
            author = "facebook" if name == "meta-llama" else name
            tags = db.execute("""SELECT DISTINCT org_country_single FROM labels
                WHERE author=? AND time < DATE '2026-11-12'""", [author]).fetchall()
            if tags != [(expected,)]:
                raise ValueError(f"Review publisher assignment for {name}")


def records(cursor):
    names = [column[0] for column in cursor.description]
    return [dict(zip(names, row)) for row in cursor.fetchall()]


def cohort(db, limit, text):
    # By prefix, not a guess about a contributor's nationality or location.
    db.execute("""CREATE OR REPLACE TEMP TABLE cohort AS
        SELECT DISTINCT child_id, publisher, yr, org, panel, relation_type
        FROM links WHERE rank_n <= ? AND (NOT ? OR task='text-generation')
    """, [limit or 10**10, text])
    coverage = records(db.execute("""
        SELECT yr, count(distinct child_id) AS eligible,
               count(distinct child_id) FILTER (WHERE panel IS NOT NULL) AS matched,
               count(distinct child_id) FILTER (WHERE panel='CN') +
               count(distinct child_id) FILTER (WHERE panel='US') -
               count(distinct child_id) FILTER (WHERE panel IS NOT NULL) AS shared
        FROM cohort GROUP BY yr ORDER BY yr
    """))
    rows = records(db.execute("""
        WITH detail AS (
          SELECT yr, panel, child_id, publisher,
                 bool_or(relation_type='quantized') AS quant,
                 bool_or(relation_type='finetune') AS tuned,
                 bool_or(relation_type='adapter') AS adapter,
                 bool_or(org != CASE WHEN panel='CN' THEN 'Qwen' ELSE 'meta-llama' END) AS other
          FROM cohort WHERE panel IS NOT NULL GROUP BY ALL
        ), sizes AS (
          SELECT yr,panel,publisher,count(*) AS n FROM detail GROUP BY ALL
        ), top AS (
          SELECT yr,panel,publisher AS largest,n AS largest_n FROM sizes
          QUALIFY row_number() OVER(PARTITION BY yr,panel ORDER BY n DESC,publisher)=1
        )
        SELECT yr,panel,count(*) AS children,count(distinct publisher) AS publishers,
               sum(quant)::BIGINT AS quantized,sum(tuned)::BIGINT AS finetune,
               sum(adapter)::BIGINT AS adapter, sum(other)::BIGINT AS without_anchor,
               largest,largest_n
        FROM detail JOIN top USING (yr,panel) GROUP BY ALL ORDER BY yr,panel
    """))
    overlap = records(db.execute("""
        SELECT yr, count(*) AS unique_publishers, count(*) FILTER (WHERE panels=2) AS both
        FROM (SELECT yr,publisher,count(distinct panel) AS panels FROM cohort
              WHERE panel IS NOT NULL GROUP BY yr,publisher)
        GROUP BY yr ORDER BY yr
    """))
    by_org = records(db.execute("""
        SELECT yr,panel,org,count(distinct child_id) AS children,
               count(distinct publisher) AS publishers
        FROM cohort WHERE panel IS NOT NULL GROUP BY ALL ORDER BY yr,panel,children DESC,org
    """))
    return dict(limit=limit, text=text, coverage=coverage, overlap=overlap, rows=rows, organizations=by_org)


def study(db, archive, labels):
    db.execute("SET TimeZone='UTC'")
    check_panel(db, labels)
    prepare_lineage(db, archive, 0)
    db.execute("CREATE TEMP TABLE panel_map(org VARCHAR PRIMARY KEY,panel VARCHAR)")
    db.executemany("INSERT INTO panel_map VALUES (?,?)", [(name, key) for key in PANEL for name in PANEL[key]])
    db.execute("""
        CREATE TEMP TABLE ranked AS
        SELECT id, pipeline_tag AS task, createdAt AS created,
               row_number() OVER (ORDER BY downloads DESC NULLS LAST, id) AS rank_n
        FROM hub_models WHERE valid_id(id);
        CREATE TEMP TABLE links AS
        WITH children AS (
          SELECT id,task,created,rank_n FROM ranked QUALIFY row_number() OVER
                (PARTITION BY id ORDER BY rank_n)=1
        ), pairs AS (
          SELECT child_id,split_part(child_id,'/',1) AS publisher,
                 split_part(parent_id,'/',1) AS org,
                 year(created) AS yr,task,rank_n,relation_type
          FROM catalog_edges JOIN children ON id=child_id
          WHERE year(created) BETWEEN 2024 AND 2026 AND month(created)<=10
            AND contains(child_id,'/') AND contains(parent_id,'/')
        )
        SELECT * FROM pairs LEFT JOIN panel_map USING(org)
        WHERE lower(publisher) != lower(org);
    """)
    checks = records(db.execute("""
        SELECT count(*) AS source_rows,count(distinct id) AS ids,
               (SELECT count(*) FROM catalog_edges) AS typed_edges,
               (SELECT count(*) FROM ranked) AS valid_rows
        FROM hub_models
    """))[0]
    return dict(snapshot="2026-11-11", panel=PANEL, checks=checks, archive=WEEKLY_URL,
                sha256=WEEKLY_HASH, labels=ANNOTATION_URL, labels_sha256=ANNOTATION_HASH,
                results=[cohort(db, n, text) for n in SAMPLE_LIMITS for text in (True, False)])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", type=Path, default=config.hubstats_parquet_path())
    parser.add_argument("--labels", type=Path, default=config.data_dir() / "research/country-source.parquet")
    parser.add_argument("--output", type=Path, default=OUTPUT)
    args = parser.parse_args()
    fetch_if_missing(args.archive, WEEKLY_URL, WEEKLY_HASH)
    verify(args.archive, WEEKLY_HASH)
    fetch_if_missing(args.labels, ANNOTATION_URL, ANNOTATION_HASH)
    verify(args.labels, ANNOTATION_HASH)
    with duckdb.connect(config={"memory_limit": "3GB", "threads": 4}) as db:
        result = study(db, args.archive, args.labels)
    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(result["checks"], args.output)


if __name__ == "__main__":
    main()
