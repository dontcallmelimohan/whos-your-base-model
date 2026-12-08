"""Precompute one snapshot's Galaxy point cloud (run from backend/)."""

import argparse

from modules.galaxy.build import build
from shared.errors import ApiError


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", help="快照 ID，省略时使用平台默认快照")
    args = parser.parse_args()
    try:
        result = build(args.snapshot)
    except ApiError as error:
        parser.exit(1, f"{error.message}\n")
    print(f"{result['snapshot_id']}: {result['n']:,} 个点，共 {result['connected_total']:,} 个有关系模型")


if __name__ == "__main__":
    main()
