#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scripts/满表双并交错.py —— 真双线程 · 满表双并交错对撞

构造“容量 4、已用 3、仅剩 1 个定符名额”的库，放两件各带 1 个新符的
待并目标件；用 Barrier 让两个线程同时调用真实的 service.归并符号(指定件号=...)
（走 sym_full_gate 的 BEGIN IMMEDIATE 世代锁票闸）。

每一轮都必须满足失败闭：
  * 恰一方归并成功（3→4 封顶，同刻签发 1 张有效满表证）；
  * 败方拿到钉死错码 ``满表仍并``，不抛异常、不写符号；
  * 终态已用 == 上限 == 4，绝不多符越顶；两张新符至多落一张；
  * 有效满表证恰 1 张，证号 SYMFULL- 前缀、四要素齐全。

连跑 3 轮（各自独立临时库），任一轮不满足则退出码 1。

直接运行：python3 scripts/满表双并交错.py
"""
from __future__ import annotations

import json
import os
import sys
import tempfile
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app import service  # noqa: E402
from app.db import connect  # noqa: E402
from app.modules.满符表拒并 import sym_full_gate as gate  # noqa: E402

轮数 = 3
CAP = 4
旧符 = ["双并旧符甲", "双并旧符乙", "双并旧符丙"]
对 = [("件-TA", "双并新符甲"), ("件-TB", "双并新符乙")]


def 备战库() -> str:
    d = tempfile.mkdtemp(prefix="symfull_dual_")
    os.environ["数据目录"] = d
    con = connect()
    gate.初始化闸(con)
    gate.钉上限(con, CAP)
    for i, name in enumerate(旧符, start=1):
        con.execute(
            "INSERT INTO 符号簿(符号,名文,件号,址值,态) VALUES(?,?,?,?, '定')",
            (name, name, "件-SEED", f"0x{0x1000 + 0x40 * (i - 1):x}"),
        )
    stash = {}
    for 件号, 新符 in 对:
        con.execute(
            "INSERT INTO 目标匣(件号,件名,架构文,态) VALUES(?,?,?, '入')",
            (件号, f"{件号}.o", "amd64"),
        )
        stash[件号] = [新符]
    con.execute(
        "INSERT INTO 元(键,值) VALUES('待并符',?) "
        "ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (json.dumps(stash, ensure_ascii=False),),
    )
    con.commit()
    con.close()
    return d


def 一轮(轮次: int) -> list[str]:
    日志: list[str] = []
    备战库()
    结果: dict[str, dict] = {}
    屏障 = threading.Barrier(2)

    def 工(标签: str, 件号: str):
        屏障.wait(timeout=10)
        t0 = time.perf_counter()
        try:
            r = service.归并符号(指定件号=件号)
            结果[标签] = r
        except Exception as e:  # 对撞也不许炸穿线程
            结果[标签] = {"ok": False, "异常": f"{type(e).__name__}: {e}"}
        日志.append(f"  [{标签}] 件号={件号} 耗时={ (time.perf_counter()-t0)*1000:.1f}ms")

    线程 = [
        threading.Thread(target=工, args=("甲线程", 对[0][0]), name="dual-A"),
        threading.Thread(target=工, args=("乙线程", 对[1][0]), name="dual-B"),
    ]
    for t in 线程:
        t.start()
    for t in 线程:
        t.join(timeout=30)
    for t in 线程:
        if t.is_alive():
            raise RuntimeError(f"轮次 {轮次}: 线程 {t.name} 未在超时内结束")

    for 标签 in ("甲线程", "乙线程"):
        r = 结果.get(标签, {"ok": False, "异常": "线程无结果"})
        if r.get("ok"):
            证 = r.get("满表证") or {}
            日志.append(
                f"  [{标签}] 胜 ok=True 归并={r.get('归并数')} 符号={r.get('符号')} "
                f"证号={证.get('证号')} 批号={证.get('批号')}"
            )
        else:
            日志.append(
                f"  [{标签}] 败 ok=False 错码={r.get('错码')} "
                f"异常={r.get('异常')} 水位={ {k: r.get('水位',{}).get(k) for k in ('已用','上限','灯态')} if r.get('水位') else None }"
            )

    # ---------------- 断言：失败闭 ----------------
    胜 = [r for r in 结果.values() if r.get("ok")]
    败 = [r for r in 结果.values() if not r.get("ok")]
    assert len(胜) == 1, f"轮次{轮次}: 应有且仅有一方成功，实际 {len(胜)}: {结果}"
    assert len(败) == 1, f"轮次{轮次}: 应有且仅有一方失败，实际 {len(败)}"
    assert 败[0].get("错码") == gate.ERR_FULL_MERGE, f"轮次{轮次}: 败方错码钉死 {gate.ERR_FULL_MERGE}，实际 {败[0]}"
    assert "异常" not in 败[0], f"轮次{轮次}: 败方不得抛异常: {败[0]}"

    con = connect()
    used = con.execute("SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'").fetchone()["c"]
    assert used == CAP, f"轮次{轮次}: 终态已用必须==上限{CAP}，实际 {used}"
    新符落 = [n for _, n in 对 if con.execute(
        "SELECT 1 FROM 符号簿 WHERE 符号=?", (n,)).fetchone()]
    assert len(新符落) == 1, f"轮次{轮次}: 两个对撞新符至多落一张，实际落了 {新符落}"
    证数 = con.execute(f"SELECT COUNT(*) c FROM {gate.CERT_TABLE} WHERE 状态='有效'").fetchone()["c"]
    assert 证数 == 1, f"轮次{轮次}: 有效满表证应恰 1 张，实际 {证数}"
    证行 = con.execute(
        f"SELECT * FROM {gate.CERT_TABLE} WHERE 状态='有效'"
    ).fetchone()
    assert 证行["证号"].startswith(gate.CERT_PREFIX)
    assert 证行["已用"] == CAP and 证行["上限"] == CAP
    assert 证行["批号"], "满表证批号不得空"
    件态 = {r["件号"]: r["态"] for r in con.execute("SELECT 件号,态 FROM 目标匣").fetchall()}
    assert list(件态.values()).count("并") == 1 and list(件态.values()).count("入") == 1, 件态
    链 = gate.验证链(con)
    con.close()
    assert 链["ok"], f"轮次{轮次}: 证链断裂 {链}"

    水 = gate.水位摘要()
    日志.append(
        f"  终态水位: 已用={水['已用']} 上限={水['上限']} 灯态={水['灯态']} "
        f"批号={水['批号']} 证号={水['证号']} 证链ok={链['ok']}"
    )
    return 日志


def main() -> int:
    print("=" * 72)
    print("满表双并交错对撞：容量钉世代锁闸 / 真双线程 / 失败闭")
    print("=" * 72)
    try:
        for i in range(1, 轮数 + 1):
            print(f"\n--- 第 {i}/{轮数} 轮（Barrier 同放）---")
            for line in 一轮(i):
                print(line)
            print(f"  ✅ 第 {i} 轮对撞失败闭：一胜一败，终态已用==上限，证恰一张")
    except AssertionError as e:
        print(f"\n❌ 双并交错断言失败: {e}")
        return 1
    except Exception as e:  # noqa: BLE001
        print(f"\n❌ 脚本异常: {type(e).__name__}: {e}")
        import traceback
        traceback.print_exc()
        return 1
    print("\n" + "=" * 72)
    print(f"✅ {轮数} 轮真双线程满表双并交错全部失败闭；败方错码钉死“{gate.ERR_FULL_MERGE}”")
    print("=" * 72)
    return 0


if __name__ == "__main__":
    sys.exit(main())
