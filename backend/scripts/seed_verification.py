"""Prepare the reproducible v7 evidence and analysis snapshots (run from backend/)."""
import argparse
import hashlib
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

from modules.catalog.importer import import_hubstats
from modules.evidence.retrieval import modelbiome
from modules.galaxy.build import build
from shared import config

HUB_REV = "b38c28f64b58f0cf74e04f9c1d9cba603590e71d"
HUB_HASH = "4353ab2884354f74665261091f06a5cfc9d6fbc37a45343f309157aa50206680"
WEEKLY_HASH = "0cda1d6f5ca95361cd79caf6fd539d37eb838a22fe1ee076b74dfd349284de77"
WEEKLY_URL = ("https://huggingface.co/datasets/hfmlsoc/hub_weekly_snapshots/resolve/"
              "6a75ae83be258c1740aa74c504a7752bca979665/models/2026-11-11/models.parquet")


def load_pinned(path, limit, *, weekly=False):
    # Same calendar label, different sources. Never assign a dataset commit to the weekly file.
    with path.open("rb") as stream:
        digest = hashlib.file_digest(stream, "sha256").hexdigest()
    if weekly and digest != WEEKLY_HASH:
        raise ValueError("This file does not match the fixed weekly archive.")
    if digest not in (HUB_HASH, WEEKLY_HASH):
        raise ValueError("Unrecognized snapshot. Use --weekly for the pinned archive or scripts.seed for local data.")
    return import_hubstats(limit, path=path, revision=HUB_REV if digest == HUB_HASH else None,
                           snapshot_date="2026-11-11", expected_hash=digest)["snapshot_id"]


def fetch_if_missing(path, url, expected):
    if path.is_file():
        return  # Both importers verify existing files before reading their rows.
    path.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=path.parent, delete=False, suffix=".part") as temp:
        part = Path(temp.name)
    try:
        with urlopen(url, timeout=90) as src, part.open("wb") as dest:
            shutil.copyfileobj(src, dest, length=1024 * 1024)
        digest = hashlib.sha256()
        with part.open("rb") as src:
            for chunk in iter(lambda: src.read(1024 * 1024), b""):
                digest.update(chunk)
        if digest.hexdigest() != expected:
            raise ValueError(f"文件校验失败: {path.name}")
        part.replace(path)
    finally:
        part.unlink(missing_ok=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=20000)
    parser.add_argument("--weekly", action="store_true", help="Use the fixed weekly archive")
    parser.add_argument("--map", action="store_true", help="Also build each map")
    parser.add_argument("dataset", choices=["modelbiome", "hubstats", "both"], default="both", nargs="?")
    args = parser.parse_args()
    raw = config.data_dir() / "raw"
    if args.dataset in ("modelbiome", "both"):
        path = raw / "modelbiome_partial_0000.parquet"
        fetch_if_missing(path, modelbiome.DATA_URL.replace("/blob/", "/resolve/"), modelbiome.SHA256)
        sid = modelbiome.import_shard(path)
        print(sid)
        if args.map:
            build(sid)
    if args.dataset in ("hubstats", "both"):
        path = config.hubstats_parquet_path()
        if args.weekly:
            path = raw / "weekly_models_2026-11-11.parquet"
            if config.hubstats_parquet_path().is_file():
                with config.hubstats_parquet_path().open("rb") as stream:
                    if hashlib.file_digest(stream, "sha256").hexdigest() == WEEKLY_HASH:
                        path = config.hubstats_parquet_path()
            fetch_if_missing(path, WEEKLY_URL, WEEKLY_HASH)
        elif not path.is_file():
            path = raw / "hf_models_2026-11-11.parquet"
            url = f"https://huggingface.co/datasets/cfahlgren1/hub-stats/resolve/{HUB_REV}/models.parquet"
            fetch_if_missing(path, url, HUB_HASH)
        sid = load_pinned(path, args.limit, weekly=args.weekly)
        print(sid)
        if args.map:
            build(sid)


if __name__ == "__main__":
    main()
