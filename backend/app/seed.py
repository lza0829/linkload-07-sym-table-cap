from __future__ import annotations

import os
from pathlib import Path

from app.db import connect, data_dir
from app.modules.满符表拒并 import sym_full_gate as gate


DDL = """
CREATE TABLE IF NOT EXISTS 元(键 TEXT PRIMARY KEY, 值 TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS 目标匣(
  件号 TEXT PRIMARY KEY, 件名 TEXT, 架构文 TEXT, 态 TEXT
);
CREATE TABLE IF NOT EXISTS 符号簿(
  符号 TEXT PRIMARY KEY, 名文 TEXT, 件号 TEXT, 址值 TEXT, 态 TEXT
);
CREATE TABLE IF NOT EXISTS 重定位笺(
  笺号 TEXT PRIMARY KEY, 符号 TEXT, 偏移 TEXT, 态 TEXT
);
CREATE TABLE IF NOT EXISTS 映像本(
  像号 TEXT PRIMARY KEY, 入口址 TEXT, 字节长 INTEGER, 态 TEXT
);
CREATE TABLE IF NOT EXISTS 段映轨(
  轨号 TEXT PRIMARY KEY, 像号 TEXT, 段名 TEXT, 起址 TEXT, 结果文 TEXT
);
CREATE TABLE IF NOT EXISTS 装载谱(
  谱号 TEXT PRIMARY KEY, 像号 TEXT, 符数 INTEGER, 重定条数 INTEGER
);
"""


def 初始化库() -> None:
    data_dir().mkdir(parents=True, exist_ok=True)
    con = connect()
    con.executescript(DDL)
    if not con.execute("SELECT 1 FROM 元 WHERE 键='序号'").fetchone():
        con.execute("INSERT INTO 元(键,值) VALUES('序号','0')")
    if not con.execute("SELECT 1 FROM 元 WHERE 键='半截脏'").fetchone():
        con.execute("INSERT INTO 元(键,值) VALUES('半截脏','0')")
    if not con.execute("SELECT 1 FROM 元 WHERE 键='下一址'").fetchone():
        con.execute("INSERT INTO 元(键,值) VALUES('下一址','4096')")
    fx = Path(os.environ.get("预置目录", str(Path(__file__).resolve().parents[2] / "fixtures")))
    pref = fx / "预置件.json"
    if pref.exists():
        raw = pref.read_text(encoding="utf-8")
    else:
        raw = '[{"件名":"boot.o","架构文":"amd64","符号":["_start","init"]}]'
    con.execute(
        "INSERT INTO 元(键,值) VALUES('预置件',?) ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (raw,),
    )
    # 07 满表闸：确保满表证表与容量钉/世代键就位（不覆盖已钉容量）。
    gate.初始化闸(con)
    con.commit()
    con.close()
