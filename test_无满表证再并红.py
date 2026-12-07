#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_无满表证再并红.py —— 07 满符表拒并 · 权威归属例

钉死裁决：满表闸只认“容量钉 + 世代锁”，不认满表证有无。
- sym_full_ok 干净满表后，删尽满表证（保留符号簿已用==上限）→
  无满表证再并，必须仍红，错码仍是 ``满表仍并``（而不是“无证放行”）；
- 失败闭不落任何符号/笺，待并件仍“入”；
- 反例 invariant：绕过闸直接把已定符顶上涨到 已用>上限 且无证 →
  水位对账判 ``证账不符``（无证却符定上涨即错），再并依旧失败闭。

可直接运行：python3 test_无满表证再并红.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))


def 备袋(袋名: str = "sym_full_ok"):
    目录 = tempfile.mkdtemp(prefix=f"symfull_{袋名}_nocert_")
    os.environ["数据目录"] = 目录
    from app import service
    from app.db import connect
    from app.modules.满符表拒并 import sym_full_gate as gate
    gate.播种料袋(袋名)
    return 目录, gate, service, connect


def test_无满表证再并仍红():
    _d, gate, service, connect = 备袋()
    con = connect()
    删 = gate.清空证档(con)
    con.commit()
    con.close()
    assert 删["删掉证"] == 1

    水 = gate.水位摘要()
    assert 水["证有无"] is False and 水["有效证数"] == 0
    assert 水["已用"] == 4 and 水["上限"] == 4
    assert 水["满表"] is True and 水["灯态"] == "满表仍并"

    r = service.归并符号()
    assert r["ok"] is False, r
    assert r["错码"] == "满表仍并", r  # 权威是容量钉，不是证链
    assert r["水位"]["证有无"] is False
    assert r["水位"]["已用"] == 4 and r["水位"]["上限"] == 4

    con = connect()
    assert con.execute("SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'").fetchone()["c"] == 4
    assert con.execute("SELECT 1 FROM 符号簿 WHERE 符号='ok_overflow_one'").fetchone() is None
    assert con.execute("SELECT 态 FROM 目标匣 WHERE 件号='件-OK-PEND'").fetchone()["态"] == "入"
    assert con.execute("SELECT COUNT(*) c FROM 重定位笺").fetchone()["c"] == 0
    con.close()


def test_半写回空后无证再并红():
    # 与 test_满表证半写回空 同一链路：torn 袋残清回空 → 无证满表 → 再并红。
    目录 = tempfile.mkdtemp(prefix="symfull_torn_nocert_")
    os.environ["数据目录"] = 目录
    from app import service
    from app.db import connect
    from app.modules.满符表拒并 import sym_full_gate as gate
    gate.播种料袋("sym_full_torn")
    r清 = service.满表证残清()
    assert r清["回空"] is True
    r = service.归并符号()
    assert r["ok"] is False and r["错码"] == "满表仍并", r
    con = connect()
    assert con.execute("SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'").fetchone()["c"] == 4
    assert con.execute("SELECT 1 FROM 符号簿 WHERE 符号='torn_overflow_one'").fetchone() is None
    con.close()


def test_无证却符定上涨即错():
    _d, gate, service, connect = 备袋()
    con = connect()
    gate.清空证档(con)
    # 旁路：不经归并闸，直接把一个新定符写进符号簿（模拟符定被抬涨）。
    con.execute(
        "INSERT INTO 符号簿(符号,名文,件号,址值,态) VALUES(?,?,?,?, '定')",
        ("bypass_rise_01", "bypass_rise_01", "件-旁路", "0x3000"),
    )
    con.commit()
    con.close()

    水 = gate.水位摘要()
    assert 水["已用"] == 5 and 水["上限"] == 4
    assert 水["故障"] == "证账不符", 水
    拉起 = gate.拉起对账()
    assert "证账不符" in 拉起["结论"], 拉起

    # 越顶状态下任何归并仍失败闭，错码钉死。
    r = service.归并符号()
    assert r["ok"] is False and r["错码"] == "满表仍并", r
    con = connect()
    assert con.execute("SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'").fetchone()["c"] == 5
    con.close()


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
    print(f"\ntest_无满表证再并红：{len(fns) - 败}/{len(fns)} 通过")
    return 1 if 败 else 0


if __name__ == "__main__":
    sys.exit(_跑全部())
