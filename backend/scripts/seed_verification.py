"""Prepare the reproducible v7 evidence and analysis snapshots (run from backend/)."""
import argparse
import hashlib
import shutil
from pathlib import Path
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

from modules.catalog.importer import import_hubstats
from modules.evidence.retrieval import modelbiome
from shared import config

HUB_REV = "b38c28f64b58f0cf74e04f9c1d9cba603590e71d"
HUB_HASH = "4353ab2884354f74665261091f06a5cfc9d6fbc37a45343f309157aa50206680"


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
    parser.add_argument("dataset", choices=["modelbiome", "hubstats", "both"], default="both", nargs="?")
    args = parser.parse_args()
    raw = config.data_dir() / "raw"
    if args.dataset in ("modelbiome", "both"):
        path = raw / "modelbiome_partial_0000.parquet"
        fetch_if_missing(path, modelbiome.DATA_URL.replace("/blob/", "/resolve/"), modelbiome.SHA256)
        print(modelbiome.import_shard(path))
    if args.dataset in ("hubstats", "both"):
        path = config.hubstats_parquet_path()
        if not path.is_file():
            path = raw / "hf_models_2026-11-11.parquet"
        url = f"https://huggingface.co/datasets/cfahlgren1/hub-stats/resolve/{HUB_REV}/models.parquet"
        fetch_if_missing(path, url, HUB_HASH)
        print(import_hubstats(20000, path=path, revision=HUB_REV, snapshot_date="2026-11-11",
                              expected_hash=HUB_HASH)["snapshot_id"])


if __name__ == "__main__":
    main()
