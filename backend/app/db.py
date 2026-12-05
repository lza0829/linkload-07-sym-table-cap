from __future__ import annotations

import os
import sqlite3
from pathlib import Path


def data_dir() -> Path:
    return Path(os.environ.get("数据目录", "data-smoke"))


def connect() -> sqlite3.Connection:
    data_dir().mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(data_dir() / "linkload.db")
    con.row_factory = sqlite3.Row
    return con


def rows(con: sqlite3.Connection, sql: str, args=()) -> list[dict]:
    return [dict(r) for r in con.execute(sql, args).fetchall()]
