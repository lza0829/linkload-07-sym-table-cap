#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scripts/满表证残清.py —— 满表证半写残证清理 + 回空后无证再并红

流程（料袋 sym_full_torn）：
  1. 播种半写料袋：已用==上限==4，残证行 SYMFULL-200001（载荷截断）
     + 数据目录/满表残证/SYMFULL-200001.half.json 残文件；
  2. 拉起对账：只读出“检出半写残证”，符号簿/序号分毫不动（禁假抬定）；
  3. 残清：删残证行、删残文件，证档回空（无有效证、无残证）；
  4. 复测：回空即“无满表证而耗尽”，再并必须红，错码钉死 满表仍并；
  5. 旁证 sym_full_ok 的完整证链可验、四要素可翻。

直接运行：python3 scripts/满表证残清.py
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import service  # noqa: E402
from app.db import connect, data_dir  # noqa: E402
from app.modules.满符表拒并 import sym_full_gate as gate  # noqa: E402


def main() -> int:
    print("=" * 72)
    print("满表证残清：半写检出 → 残清回空 → 无证再并红")
    print("=" * 72)

    d = tempfile.mkdtemp(prefix="symfull_torn_clean_")
    os.environ["数据目录"] = d
    print(f"[库目录] {d}")

    gate.播种料袋("sym_full_torn")
    残文件 = data_dir() / gate.RESIDUE_DIR / "SYMFULL-200001.half.json"

    # ---- 1. 半写拉起：诚实对账 ----
    拉起前 = gate.拉起对账()
    print("\n[1] 拉起对账（只读，禁假抬定）")
    print("    结论:", 拉起前["结论"])
    print("    水位:", {k: 拉起前["水位"][k] for k in
                    ("已用", "上限", "满表", "灯态", "证有无", "残证数", "故障")})
    print("    残证行:", [r["证号"] for r in 拉起前["残"]["残证行"]])
    print("    残文件:", 拉起前["残"]["残文件"])
    assert 拉起前["残"]["残证行"], "应检出半写残证行"
    assert 拉起前["残"]["残文件"] == ["SYMFULL-200001.half.json"]
    assert 残文件.exists(), "残文件应在盘上"

    con = connect()
    定符前 = sorted(r["符号"] for r in con.execute(
        "SELECT 符号 FROM 符号簿 WHERE 态='定'").fetchall())
    序号前 = con.execute("SELECT 值 FROM 元 WHERE 键='序号'").fetchone()["值"]
    con.close()

    # ---- 2. 残清回空 ----
    print("\n[2] 执行残清 满表证残清()")
    清 = service.满表证残清()
    print("    回执:", {k: 清[k] for k in
                    ("清掉残证", "清掉残文件", "有效证数", "残证余", "回空")})
    assert 清["清掉残证"] == 1
    assert 清["清掉残文件"] == 1
    assert 清["回空"] is True, 清
    assert not 残文件.exists(), "残文件必须删除"

    档 = gate.证档()
    assert 档["最新"] is None and 档["链"] == [], "证档应回空"
    水后 = gate.水位摘要()
    print("    回空后水位:", {k: 水后[k] for k in
                      ("已用", "上限", "满表", "灯态", "证有无", "残证数")})
    assert 水后["已用"] == 4 and 水后["上限"] == 4
    assert 水后["证有无"] is False and 水后["残证数"] == 0
    assert 水后["灯态"] == "满表仍并"  # 耗尽不得画可并

    con = connect()
    定符后 = sorted(r["符号"] for r in con.execute(
        "SELECT 符号 FROM 符号簿 WHERE 态='定'").fetchall())
    序号后 = con.execute("SELECT 值 FROM 元 WHERE 键='序号'").fetchone()["值"]
    con.close()
    assert 定符后 == 定符前 == [
        "torn_full_four", "torn_full_one", "torn_full_three", "torn_full_two"], "残清不得动符号簿"
    assert 序号后 == 序号前 == "0", "残清不得动序号"
    print("    禁假抬定 ✓：符号簿四符与序号均未变")

    # ---- 3. 回空后无证再并红 ----
    print("\n[3] 回空后再并（无满表证、已用==上限）")
    r = service.归并符号()
    print("    归并回执:", {k: r.get(k) for k in ("ok", "错码", "闸", "件号")})
    assert r["ok"] is False, r
    assert r["错码"] == gate.ERR_FULL_MERGE == "满表仍并", r
    con = connect()
    assert con.execute("SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'").fetchone()["c"] == 4
    assert con.execute("SELECT 1 FROM 符号簿 WHERE 符号='torn_overflow_one'").fetchone() is None
    assert con.execute("SELECT 态 FROM 目标匣 WHERE 件号='件-TORN-PEND'").fetchone()["态"] == "入"
    con.close()
    print("    无证再并红 ✓：容量钉权威拒并，败方错码 满表仍并，失败闭")

    # ---- 4. 旁证 sym_full_ok 完整证链 ----
    d2 = tempfile.mkdtemp(prefix="symfull_ok_chain_")
    os.environ["数据目录"] = d2
    gate.播种料袋("sym_full_ok")
    档ok = gate.证档()
    证 = 档ok["最新"]
    链 = gate.验证链(gate.connect())
    print("\n[4] 旁证 sym_full_ok 满表证可翻")
    print(f"    证号={证['证号']} 批号={证['批号']} 已用={证['已用']} 上限={证['上限']} "
          f"前证号={证['前证号']} 链ok={链['ok']}")
    assert 证["证号"] == "SYMFULL-100001" and 证["批号"] == "批-1001"
    assert 证["已用"] == 4 and 证["上限"] == 4 and 链["ok"]

    print("\n" + "=" * 72)
    print("✅ 满表证残清全链路通过：半写检出 → 残清回空 → 禁假抬定 → 无证再并红")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except AssertionError as e:
        print(f"\n❌ 残清脚本断言失败: {e}")
        sys.exit(1)
    except Exception as e:  # noqa: BLE001
        print(f"\n❌ 脚本异常: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)
