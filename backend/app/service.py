from __future__ import annotations

import json

from app.db import connect, rows
from app.modules.满符表拒并 import sym_full_gate as gate


def _next(con, prefix: str) -> str:
    n = int(con.execute("SELECT 值 FROM 元 WHERE 键='序号'").fetchone()["值"]) + 1
    con.execute("UPDATE 元 SET 值=? WHERE 键='序号'", (str(n),))
    return f"{prefix}-{n:04d}"


def _next_addr(con) -> str:
    n = int(con.execute("SELECT 值 FROM 元 WHERE 键='下一址'").fetchone()["值"])
    con.execute("UPDATE 元 SET 值=? WHERE 键='下一址'", (str(n + 64),))
    return hex(n)


def 链况览() -> dict:
    con = connect()
    g = {
        "件入": con.execute("SELECT COUNT(*) c FROM 目标匣 WHERE 态 IN ('入','并')").fetchone()["c"],
        "符定": con.execute("SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'").fetchone()["c"],
        "笺写": con.execute("SELECT COUNT(*) c FROM 重定位笺 WHERE 态='写'").fetchone()["c"],
        "像落": con.execute("SELECT COUNT(*) c FROM 映像本 WHERE 态='落'").fetchone()["c"],
        "轨成": con.execute("SELECT COUNT(*) c FROM 段映轨 WHERE 结果文='成'").fetchone()["c"],
        "谱行": con.execute("SELECT COUNT(*) c FROM 装载谱").fetchone()["c"],
        "半截脏": con.execute("SELECT 值 FROM 元 WHERE 键='半截脏'").fetchone()["值"] == "1",
    }
    # 07 满表闸：链眉栏水位与符号簿页水位同源——都由 sym_full_gate._读水位 一次算出。
    水 = gate.水位摘要(con)
    g.update({
        "已用": 水["已用"], "上限": 水["上限"], "余量": 水["余量"],
        "满表": 水["满表"], "灯态": 水["灯态"], "可并": 水["可并"],
        "世代": 水["世代"], "批号": 水["批号"], "证号": 水["证号"],
        "证有无": 水["证有无"], "残证数": 水["残证数"], "故障": 水["故障"],
    })
    con.close()
    return g


def 列表(名: str) -> list[dict]:
    table = {
        "目标匣": "目标匣",
        "符号簿": "符号簿",
        "重定位笺": "重定位笺",
        "映像本": "映像本",
        "段映轨": "段映轨",
        "装载谱": "装载谱",
    }.get(名)
    if not table:
        return []
    con = connect()
    out = rows(con, f"SELECT * FROM {table} ORDER BY 1")
    con.close()
    return out


def 链核位() -> dict:
    g = 链况览()
    半截 = g["半截脏"]
    齐 = (not 半截) and g["件入"] > 0 and g["符定"] > 0 and g["像落"] > 0
    return {
        "核对位": "通过" if 齐 else "未齐",
        "件入": g["件入"],
        "符定": g["符定"],
        "像落": g["像落"],
        "半截脏": 半截,
        # 07 满表闸：链核位交四样——批号、满表证有无、已用、上限（同源水位）。
        "批号": g.get("批号"),
        "满表证有无": g.get("证有无"),
        "已用": g.get("已用", g["符定"]),
        "上限": g.get("上限"),
        "证号": g.get("证号"),
        "灯态": g.get("灯态"),
        "残证数": g.get("残证数"),
    }


def 链面清匣() -> dict:
    con = connect()
    for t in ("目标匣", "符号簿", "重定位笺", "映像本", "段映轨", "装载谱"):
        con.execute(f"DELETE FROM {t}")
    con.execute("UPDATE 元 SET 值='0' WHERE 键='半截脏'")
    con.execute("UPDATE 元 SET 值='0' WHERE 键='序号'")
    con.execute("UPDATE 元 SET 值='4096' WHERE 键='下一址'")
    con.execute(
        "INSERT INTO 元(键,值) VALUES('待并符','{}') ON CONFLICT(键) DO UPDATE SET 值='{}'"
    )
    # 07 满表闸：清匣同时把满表证账/世代/批号序归位，容量钉回到默认钉值。
    gate.清闸账(con, 重置钉=True)
    con.commit()
    con.close()
    return {"ok": True, "件入": 0, "像落": 0}


def 纳入目标件(件名: str = "boot.o") -> dict:
    con = connect()
    packs = json.loads(con.execute("SELECT 值 FROM 元 WHERE 键='预置件'").fetchone()["值"])
    by = {p["件名"]: p for p in packs}
    if 件名 not in by:
        con.close()
        return {"ok": False, "错码": "无此件"}
    if con.execute("SELECT 1 FROM 目标匣 WHERE 件名=?", (件名,)).fetchone():
        con.close()
        return {"ok": False, "错码": "件已入"}
    p = by[件名]
    件号 = _next(con, "件")
    con.execute(
        "INSERT INTO 目标匣(件号,件名,架构文,态) VALUES(?,?,?,?)",
        (件号, p["件名"], p["架构文"], "入"),
    )
    row = con.execute("SELECT 值 FROM 元 WHERE 键='待并符'").fetchone()
    stash = json.loads(row["值"]) if row else {}
    stash[件号] = p.get("符号", [])
    con.execute(
        "INSERT INTO 元(键,值) VALUES('待并符',?) ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (json.dumps(stash, ensure_ascii=False),),
    )
    con.commit()
    行 = rows(con, "SELECT * FROM 目标匣 WHERE 件号=?", (件号,))
    con.close()
    return {"ok": True, "件号": 件号, "件名": 件名, "行": 行}


def 归并符号(指定件号: str | None = None) -> dict:
    con = connect()
    try:
        if con.execute("SELECT 值 FROM 元 WHERE 键='半截脏'").fetchone()["值"] == "1":
            return {"ok": False, "错码": "半截脏"}
        if 指定件号:
            obj = con.execute(
                "SELECT * FROM 目标匣 WHERE 件号=? AND 态='入' ORDER BY 件号 LIMIT 1",
                (指定件号,),
            ).fetchone()
        else:
            obj = con.execute("SELECT * FROM 目标匣 WHERE 态='入' ORDER BY 件号 LIMIT 1").fetchone()
        if not obj:
            return {"ok": False, "错码": "无入件"}
        row = con.execute("SELECT 值 FROM 元 WHERE 键='待并符'").fetchone()
        stash = json.loads(row["值"]) if row else {}
        syms = stash.get(obj["件号"], ["_start"])

        # ★ 07 满表闸：唯一权威 = 容量钉 + 世代锁票（sym_full_gate）。
        #   闸内 BEGIN IMMEDIATE 持锁数已用、算新增、判顶；耗尽即失败闭，
        #   错码钉死“满表仍并”，且在任何符号写入之前回滚。
        try:
            票 = gate.闸前验容(con, syms)
        except gate.满表拒并Error as e:
            return {
                "ok": False,
                "错码": e.错码,
                "闸": "容量钉世代锁",
                "件号": obj["件号"],
                "水位": e.水位,
            }

        added = []
        # 以闸内持锁算出的去重新增为准，保证“判多少、写多少”。
        for name in 票["新增"]:
            addr = _next_addr(con)
            con.execute(
                "INSERT INTO 符号簿(符号,名文,件号,址值,态) VALUES(?,?,?,?,?)",
                (name, name, obj["件号"], addr, "定"),
            )
            added.append(name)
            笺号 = _next(con, "笺")
            con.execute(
                "INSERT INTO 重定位笺(笺号,符号,偏移,态) VALUES(?,?,?,?)",
                (笺号, name, "0x10", "待"),
            )
        # 归并与满表证同刻：填到顶的跨越在本事务内签发满表证，一起提交。
        证 = gate.闸后落证(con, 票, obj["件号"])
        con.execute("UPDATE 目标匣 SET 态='并' WHERE 件号=?", (obj["件号"],))
        con.commit()
        out = {"ok": True, "件号": obj["件号"], "归并数": len(added), "符号": added}
        if 证:
            out["满表证"] = 证
        out["水位"] = gate.水位摘要(con)
        return out
    finally:
        con.close()


def 写重定位() -> dict:
    con = connect()
    note = con.execute("SELECT * FROM 重定位笺 WHERE 态='待' ORDER BY 笺号 LIMIT 1").fetchone()
    if not note:
        con.close()
        return {"ok": False, "错码": "无待笺"}
    sym = con.execute("SELECT * FROM 符号簿 WHERE 符号=? AND 态='定'", (note["符号"],)).fetchone()
    if not sym:
        con.close()
        return {"ok": False, "错码": "符未定"}
    con.execute("UPDATE 重定位笺 SET 态='写' WHERE 笺号=?", (note["笺号"],))
    con.commit()
    con.close()
    return {"ok": True, "笺号": note["笺号"], "符号": note["符号"], "址值": sym["址值"]}


def 落盘映像() -> dict:
    con = connect()
    if con.execute("SELECT 值 FROM 元 WHERE 键='半截脏'").fetchone()["值"] == "1":
        con.close()
        return {"ok": False, "错码": "半截脏"}
    n_sym = con.execute("SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'").fetchone()["c"]
    n_rel = con.execute("SELECT COUNT(*) c FROM 重定位笺 WHERE 态='写'").fetchone()["c"]
    if n_sym < 1 or n_rel < 1:
        con.close()
        return {"ok": False, "错码": "未齐链"}
    entry = con.execute("SELECT 址值 FROM 符号簿 WHERE 态='定' ORDER BY 符号 LIMIT 1").fetchone()["址值"]
    像号 = _next(con, "像")
    字节长 = 256 + n_sym * 32 + n_rel * 8
    con.execute(
        "INSERT INTO 映像本(像号,入口址,字节长,态) VALUES(?,?,?,?)",
        (像号, entry, 字节长, "落"),
    )
    轨号 = _next(con, "轨")
    con.execute(
        "INSERT INTO 段映轨(轨号,像号,段名,起址,结果文) VALUES(?,?,?,?,?)",
        (轨号, 像号, ".text", entry, "成"),
    )
    谱号 = _next(con, "谱")
    con.execute(
        "INSERT INTO 装载谱(谱号,像号,符数,重定条数) VALUES(?,?,?,?)",
        (谱号, 像号, n_sym, n_rel),
    )
    con.commit()
    con.close()
    return {"ok": True, "像号": 像号, "入口址": entry, "字节长": 字节长}


def 钉段映轨() -> dict:
    con = connect()
    img = con.execute("SELECT * FROM 映像本 WHERE 态='落' ORDER BY 像号 DESC LIMIT 1").fetchone()
    if not img:
        con.close()
        return {"ok": False, "错码": "无落像"}
    轨号 = _next(con, "轨")
    con.execute(
        "INSERT INTO 段映轨(轨号,像号,段名,起址,结果文) VALUES(?,?,?,?,?)",
        (轨号, img["像号"], ".data", hex(int(img["入口址"], 16) + 0x200), "成"),
    )
    con.commit()
    con.close()
    return {"ok": True, "轨号": 轨号, "像号": img["像号"]}


def 抽装载谱() -> dict:
    con = connect()
    img = con.execute("SELECT * FROM 映像本 WHERE 态='落' ORDER BY 像号 DESC LIMIT 1").fetchone()
    if not img:
        con.close()
        return {"ok": False, "错码": "无落像"}
    n_sym = con.execute("SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'").fetchone()["c"]
    n_rel = con.execute("SELECT COUNT(*) c FROM 重定位笺 WHERE 态='写'").fetchone()["c"]
    谱号 = _next(con, "谱")
    con.execute(
        "INSERT INTO 装载谱(谱号,像号,符数,重定条数) VALUES(?,?,?,?)",
        (谱号, img["像号"], n_sym, n_rel),
    )
    con.commit()
    con.close()
    return {"ok": True, "谱号": 谱号, "像号": img["像号"]}


def 打半截链票() -> dict:
    con = connect()
    con.execute("UPDATE 元 SET 值='1' WHERE 键='半截脏'")
    img = con.execute("SELECT * FROM 映像本 WHERE 态='落' ORDER BY 像号 DESC LIMIT 1").fetchone()
    if img:
        con.execute("UPDATE 映像本 SET 态='脏' WHERE 像号=?", (img["像号"],))
    con.commit()
    con.close()
    return {"ok": True, "半截脏": True}


# ---------------------------------------------------------------- 07 满表闸

def 满表水位() -> dict:
    """链眉栏/符号簿页/链核位同源水位（直接委托闸模块唯一摘要）。"""
    return gate.水位摘要()


def 满表证档() -> dict:
    """翻满表证：最新有效证 + 证号链全档（批号/已用/上限/证号可翻）。"""
    return gate.证档()


def 满表装袋(袋名: str = "sym_full_ok") -> dict:
    """把工程料袋（sym_full_ok / sym_full_torn）物化进当前库，供手测联调。"""
    gate.播种料袋(袋名)
    return {"ok": True, "袋名": 袋名, "水位": gate.水位摘要()}


def 满表灌满() -> dict:
    """手测“灌满定符”：补灌到容量钉上限，跨越时同刻签发满表证。"""
    con = connect()
    try:
        r = gate.灌满到顶(con)
        con.commit()
        return {"ok": True, **r}
    except gate.满表拒并Error as e:
        con.rollback()
        return {"ok": False, "错码": e.错码, "水位": e.水位}
    finally:
        con.close()


def 废符(符号名: str | None = None) -> dict:
    """废符复测：置 态='废'，同事务作废旧满表证并推进世代（废符后键拆开）。"""
    con = connect()
    try:
        r = gate.废符号(con, 符号名)
        if r.get("ok"):
            con.commit()
        else:
            con.rollback()
        return r
    finally:
        con.close()


def 满表证半写() -> dict:
    """造一次半写残证（残行 + 截断载荷 + .half.json），供半写回空演练。"""
    con = connect()
    try:
        r = gate.注入半写残证(con)
        con.commit()
        return {"ok": True, **r, "拉起对账": gate.拉起对账(con)}
    finally:
        con.close()


def 满表证残清() -> dict:
    """残清：删半写残证行与残文件，回空但不碰符号簿已定数。"""
    con = connect()
    try:
        r = gate.残清残证(con)
        con.commit()
        return {"ok": True, **r}
    finally:
        con.close()
