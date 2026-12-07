#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_满表证半写回空.py —— 07 满符表拒并 · 半写恢复例

场景（料袋 sym_full_torn：四符已定、已用==上限==4，但满表证半写）：
- 满表证表有一条 状态='残' 的残行（载荷截断），数据目录 满表残证/ 有
  SYMFULL-200001.half.json 半截文件；
- 拉起对账只准诚实读数，检出残证，**禁假抬定**（不得补造符号/把已用改大）；
- 残清后残行与残文件尽去，有效证为 0 → “回空”；
- 符号簿已定数与序号分毫不动；耗尽水位仍在，灯不得画可并。

可直接运行：python3 test_满表证半写回空.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))


def 备袋(袋名: str = "sym_full_torn"):
    目录 = tempfile.mkdtemp(prefix=f"symfull_{袋名}_torn_")
    os.environ["数据目录"] = 目录
    from app import service
    from app.db import connect, data_dir
    from app.modules.满符表拒并 import sym_full_gate as gate
    gate.播种料袋(袋名)
    return 目录, gate, service, connect, data_dir


def _定符清单(con):
    return sorted(r["符号"] for r in con.execute(
        "SELECT 符号 FROM 符号簿 WHERE 态='定'"
    ).fetchall())


def test_半写残证可检出且拉起不抬定():
    _d, gate, _service, connect, _data_dir = 备袋()
    拉起 = gate.拉起对账()
    assert 拉起["残"]["残证行"], 拉起
    assert 拉起["残"]["残文件"] == ["SYMFULL-200001.half.json"], 拉起
    assert "残证" in 拉起["结论"], 拉起
    水 = 拉起["水位"]
    assert 水["已用"] == 4 and 水["上限"] == 4
    assert 水["残证数"] == 1 and 水["故障"] == "满表证残"
    assert 水["灯态"] == "满表仍并"  # 耗尽优先，绝不画可并

    con = connect()
    前符 = _定符清单(con)
    前序号 = con.execute("SELECT 值 FROM 元 WHERE 键='序号'").fetchone()["值"]
    con.close()
    assert 前符 == ["torn_full_four", "torn_full_one", "torn_full_three", "torn_full_two"]

    # 再拉一次对账（只读），账不变。
    gate.拉起对账()
    con = connect()
    assert _定符清单(con) == 前符
    assert con.execute("SELECT 值 FROM 元 WHERE 键='序号'").fetchone()["值"] == 前序号 == "0"
    con.close()


def test_残清后证档回空():
    _d, gate, service, connect, data_dir = 备袋()
    残文件 = data_dir() / "满表残证" / "SYMFULL-200001.half.json"
    assert 残文件.exists()

    r = service.满表证残清()
    assert r["ok"] is True, r
    assert r["清掉残证"] == 1, r
    assert r["清掉残文件"] == 1, r
    assert r["残证余"] == 0
    assert r["有效证数"] == 0
    assert r["回空"] is True, r

    档 = gate.证档()
    assert 档["最新"] is None
    assert 档["链"] == []  # 唯一的残行已删，证档回空
    残 = gate.检残()
    assert 残["残证行"] == [] and 残["残文件"] == []
    assert not 残文件.exists()

    水 = gate.水位摘要()
    assert 水["证有无"] is False and 水["残证数"] == 0
    assert 水["已用"] == 4 and 水["上限"] == 4  # 真实水位仍在
    assert 水["满表"] is True and 水["灯态"] == "满表仍并"


def test_残清不假抬定():
    _d, gate, service, connect, _data_dir = 备袋()
    con = connect()
    前数 = con.execute("SELECT COUNT(*) c FROM 符号簿").fetchone()["c"]
    前定 = con.execute("SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'").fetchone()["c"]
    前序号 = con.execute("SELECT 值 FROM 元 WHERE 键='序号'").fetchone()["值"]
    con.close()

    service.满表证残清()

    con = connect()
    assert con.execute("SELECT COUNT(*) c FROM 符号簿").fetchone()["c"] == 前数 == 4
    assert con.execute("SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'").fetchone()["c"] == 前定 == 4
    assert con.execute("SELECT 值 FROM 元 WHERE 键='序号'").fetchone()["值"] == 前序号
    assert _定符清单(con) == [
        "torn_full_four", "torn_full_one", "torn_full_three", "torn_full_two"]
    con.close()


def test_回空后拉起结论转无证满表():
    _d, gate, service, _connect, _data_dir = 备袋()
    service.满表证残清()
    拉起 = gate.拉起对账()
    assert "无有效满表证" in 拉起["结论"], 拉起


def _跑全部() -> int:
    fns = [(k, v) for k, v in sorted(globals().items())
           if k.startswith("test_") and callable(v)]
    败 = 0
    for 名, fn in fns:
        try:
            fn()
            print(f"PASS {名}")
        except Exception as e:  # noqa: BLE001
            败 += 1
            print(f"FAIL {名}: {type(e).__name__}: {e}")
            import traceback
            traceback.print_exc()
    print(f"\ntest_满表证半写回空：{len(fns) - 败}/{len(fns)} 通过")
    return 1 if 败 else 0


if __name__ == "__main__":
    sys.exit(_跑全部())
