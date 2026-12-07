#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_满表归并红.py —— 07 满符表拒并 · 红例

场景（料袋 sym_full_ok：seed 已用 == 上限 == 4，带完整满表证）：
1. 可定符号耗尽后，归并必须失败闭，败方错码钉死为 ``满表仍并``；
2. 满表证必须能翻到四要素：批号、已用、上限、证号（证号前缀 SYMFULL-）；
3. 链核位同屏交出：批号 / 满表证有无 / 已用 / 上限；
4. 拒并不许写半个符号、不许把待并件翻成“并”。

可直接运行：python3 test_满表归并红.py
也可 pytest：pytest test_满表归并红.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))


def 备袋(袋名: str = "sym_full_ok"):
    目录 = tempfile.mkdtemp(prefix=f"symfull_{袋名}_red_")
    os.environ["数据目录"] = 目录
    from app import service
    from app.db import connect
    from app.modules.满符表拒并 import sym_full_gate as gate
    gate.播种料袋(袋名)
    return 目录, gate, service, connect


def test_满表归并红_错码钉死():
    _d, gate, service, connect = 备袋()
    r = service.归并符号()
    assert r["ok"] is False, r
    assert r["错码"] == "满表仍并", r  # 耗尽仍并败方错码钉死
    assert r.get("闸") == "容量钉世代锁", r
    水 = r["水位"]
    assert 水["已用"] == 4 and 水["上限"] == 4, 水
    assert 水["满表"] is True and 水["可并"] is False, 水
    assert 水["灯态"] == "满表仍并", 水

    # 失败闭：符号簿仍是 seed 的四符，越顶新符未落，待并件仍“入”，无笺。
    con = connect()
    assert con.execute("SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'").fetchone()["c"] == 4
    assert con.execute("SELECT 1 FROM 符号簿 WHERE 符号='ok_overflow_one'").fetchone() is None
    assert con.execute("SELECT 态 FROM 目标匣 WHERE 件号='件-OK-PEND'").fetchone()["态"] == "入"
    assert con.execute("SELECT COUNT(*) c FROM 重定位笺").fetchone()["c"] == 0
    con.close()


def test_满表证四要素可翻():
    _d, gate, _service, _connect = 备袋()
    档 = gate.证档()
    证 = 档["最新"]
    assert 证 is not None, "满表证必须可翻"
    for 键 in ("批号", "已用", "上限", "证号"):
        assert 证.get(键) not in (None, ""), f"满表证缺要素 {键}: {证}"
    assert 证["批号"] == "批-1001"
    assert 证["已用"] == 4
    assert 证["上限"] == 4
    assert 证["证号"] == "SYMFULL-100001"
    assert 证["证号"].startswith(gate.CERT_PREFIX)


def test_前缀满表():
    _d, gate, _service, _connect = 备袋()
    for 证 in gate.证档()["链"]:
        if 证["状态"] == "有效":
            assert 证["证号"].startswith("SYMFULL-"), 证


def test_链核位交批号证有无已用上限():
    _d, _gate, service, _connect = 备袋()
    核 = service.链核位()
    assert 核["批号"] == "批-1001", 核
    assert 核["满表证有无"] is True, 核
    assert 核["已用"] == 4 and 核["上限"] == 4, 核
    assert 核["证号"] == "SYMFULL-100001", 核
    assert 核["灯态"] == "满表仍并", 核


def test_链况览同源带水位():
    _d, _gate, service, _connect = 备袋()
    览 = service.链况览()
    assert 览["符定"] == 4 == 览["已用"], 览  # 符定与已用同一计数源
    assert 览["上限"] == 4 and 览["满表"] is True
    assert 览["批号"] == "批-1001" and 览["证号"] == "SYMFULL-100001"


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
    print(f"\ntest_满表归并红：{len(fns) - 败}/{len(fns)} 通过")
    return 1 if 败 else 0


if __name__ == "__main__":
    sys.exit(_跑全部())
