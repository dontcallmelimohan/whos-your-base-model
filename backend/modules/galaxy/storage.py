"""Read immutable layout databases produced by the offline builder."""

from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path
import sqlite3

from shared import config
from shared.errors import not_ready


def layout_path(snapshot_id: str) -> Path:
    key = sha256(snapshot_id.encode()).hexdigest()
    db = config.db_path()
    return db.with_name(f"{db.name}.galaxy") / f"{key}.db"


@contextmanager
def read_layout(snapshot_id: str):
    path = layout_path(snapshot_id)
    try:
        conn = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True)
    except sqlite3.OperationalError as error:
        if path.exists():
            raise
        raise not_ready("此快照尚未生成 Galaxy 点云，请先运行 scripts.build_galaxy") from error
    conn.row_factory = sqlite3.Row
    try:
        yield conn
    finally:
        conn.close()
