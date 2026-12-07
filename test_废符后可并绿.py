#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_废符后可并绿.py —— 07 满符表拒并 · 绿例

满表（sym_full_ok）→ 废一个已定符（态 定→废，已用 4→3）：
1. 旧满表证同事务作废、世代推进，满表键与废符后键拆开；
2. 水位转“可并”，满表灯不得再画满表拒并；
3. 再归并带新符的待并件 → 成功（绿），恰好重新填到上限；
4. 同刻签发新满表证：新证号（SYMFULL- 前缀、不等于旧号）、
   批号推进、前证号链接旧证，证链可翻。

可直接运行：python3 test_废符后可并绿.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "backend"))


def 备袋(袋名: str = "sym_full_ok"):
    目录 = tempfile.mkdtemp(prefix=f"symfull_{袋名}_green_")
    os.environ["数据目录"] = 目录
    from app import service
    from app.db import connect
    from app.modules.满符表拒并 import sym_full_gate as gate
    gate.播种料袋(袋名)
    return 目录, gate, service, connect


def test_废符后水位转可并():
    _d, gate, service, _connect = 备袋()
    assert gate.水位摘要()["灯态"] == "满表仍并"

    r = service.废符("ok_full_alpha")
    assert r["ok"] is True, r
    assert r["废符"] == "ok_full_alpha"
    assert r["旧证号"] == "SYMFULL-100001", r

    水 = gate.水位摘要()
    assert 水["已用"] == 3 and 水["上限"] == 4, 水
    assert 水["余量"] == 1
    assert 水["可并"] is True and 水["灯态"] == "可并", 水
    assert 水["满表"] is False
    assert 水["证有无"] is False  # 旧封顶证已作废
    assert 水["世代"] == 2          # 废符开新世代


def test_旧证作废留链_新旧键拆开():
    _d, gate, service, _connect = 备袋()
    service.废符("ok_full_alpha")
    档 = gate.证档()
    旧 = [c for c in 档["链"] if c["证号"] == "SYMFULL-100001"]
    assert len(旧) == 1 and 旧[0]["状态"] == "作废", 档
    assert gate.验证链(gate.connect())["ok"] is True


def test_废符后归并成功并同刻发新证():
    _d, gate, service, connect = 备袋()
    service.废符("ok_full_alpha")

    r = service.归并符号()
    assert r["ok"] is True, r
    assert r["件号"] == "件-OK-PEND", r
    assert r["归并数"] == 1 and r["符号"] == ["ok_overflow_one"], r

    证 = r.get("满表证")
    assert 证 is not None, r  # 填到顶的同刻必须落证
    assert 证["证号"].startswith("SYMFULL-")
    assert 证["证号"] != "SYMFULL-100001"
    assert 证["批号"] == "批-1002", 证          # 批序 1001 → 1002
    assert 证["已用"] == 4 and 证["上限"] == 4
    assert 证["世代"] == 2                        # 绑定废符后的新世代
    assert 证["前证号"] == "SYMFULL-100001"      # 证号链接旧满表键

    水 = gate.水位摘要()
    assert 水["已用"] == 4 and 水["上限"] == 4
    assert 水["满表"] is True and 水["灯态"] == "满表仍并"
    assert 水["证号"] == 证["证号"] and 水["批号"] == "批-1002"
    assert 水["世代"] == 3                        # 封顶后闭合到下一世代

    # 链完整：旧证作废 + 新证有效，前链不断，前缀全对。
    档 = gate.证档()
    assert len(档["链"]) == 2
    assert 档["最新"]["证号"] == 证["证号"]
    assert gate.验证链(connect())["ok"] is True

    # 待并件已翻“并”；新符确在符号簿为定。
    con = connect()
    assert con.execute("SELECT 态 FROM 目标匣 WHERE 件号='件-OK-PEND'").fetchone()["态"] == "并"
    assert con.execute("SELECT 态 FROM 符号簿 WHERE 符号='ok_overflow_one'").fetchone()["态"] == "定"
    assert con.execute("SELECT 态 FROM 符号簿 WHERE 符号='ok_full_alpha'").fetchone()["态"] == "废"
    con.close()


def test_废末符默认选择也可绿():
    _d, gate, service, _connect = 备袋()
    # 不显式给名：废最后一个定符（rowid 最大 = ok_full_delta）
    r = service.废符()
    assert r["ok"] is True and r["废符"] == "ok_full_delta", r
    assert gate.水位摘要()["已用"] == 3 and gate.水位摘要()["可并"] is True
    r2 = service.归并符号()
    assert r2["ok"] is True, r2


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
    print(f"\ntest_废符后可并绿：{len(fns) - 败}/{len(fns)} 通过")
    return 1 if 败 else 0


if __name__ == "__main__":
    sys.exit(_跑全部())
