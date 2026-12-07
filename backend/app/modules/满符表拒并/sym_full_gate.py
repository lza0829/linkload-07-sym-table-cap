# -*- coding: utf-8 -*-
"""满符表拒并 · sym_full_gate（07-sym-table-cap 工程袋核心模块）

权威裁决（本袋自行钉死，只许一种）
----------------------------------
满表闸的**唯一拒并权威 = 容量钉（元.符表上限）+ 世代锁票**：

    在 `BEGIN IMMEDIATE` 持写锁的同一事务内，
        已用 = COUNT(符号簿 WHERE 态='定')      # 符号簿主写，唯一水位源
        上限 = 容量钉值 元.符表上限             # 钉死，运营不得随手改大
        若 已用 + 本次新增 > 上限 → 失败闭，错码钉死为 ``满表仍并``

满表证（表 ``满表证``，证号前缀 ``SYMFULL-``，带 ``前证号`` 链）只是
**同刻落账的证据**：归并把表填到顶的那个事务里，符号行与满表证一起提交
（同刻成败）；它记录 批号 / 已用 / 上限 / 证号，供翻证与对屏。
证链**不参与**放行/拒并判定——因此：

* 有干净满表证（sym_full_ok）→ 耗尽归并红；
* 证被删尽、只剩已用==上限（无满表证再并）→ 照样红（test_无满表证再并红）；
* 半写残证（sym_full_torn）→ 检出 ``满表证残``，残清回空后仍按容量红；
* 废符使已用跌破上限 → 旧证同事务作废、世代推进，新键新证，归并转绿。

并行双权威（既看容量钉又看证号链来拒并、或两处各写一份已用/上限）会让
已用与上限摘要拧花，故本模块所有摘要都由 ``水位摘要`` 一次算出，链核位、
链况览、符号簿页、链眉栏、前端水位条全部同源读它。

邻题模块 ``段容量钉``、``封印拒落像`` 的料名/概念禁止进入本袋；本袋的
容量钉只管符号簿这一张表。
"""
from __future__ import annotations

import json
import shutil
from datetime import datetime, timezone, timedelta
from pathlib import Path

from app.db import connect, data_dir

# 注意：底座 DDL 延迟导入（见 _底座DDL），避免 app.seed ↔ 本袋顶层循环导入。

# ---------------------------------------------------------------- 钉死常量

CERT_PREFIX = "SYMFULL-"          # 前缀满表：所有正式满表证号此前缀
ERR_FULL_MERGE = "满表仍并"        # 耗尽仍并：败方错码，钉死不许改
ERR_TORN = "满表证残"              # 半写残证未清，失败闭
ERR_CERT_MISSING = "满表证缺"      # 容量已尽而有效证不在（仅摘要告警语义）
ERR_LEDGER = "证账不符"            # 无证却符定上涨 / 已用越顶

DEFAULT_CAP = 4                   # 容量钉默认值；两只料袋均钉 4
KEY_CAP = "符表上限"               # 容量钉键（本袋唯一上限源）
KEY_GEN = "符表世代"               # 世代锁票世代
KEY_BATCH_SEQ = "满表批序"         # 批号自增序（批-0001）
KEY_CERT_SEQ = "满表证序"          # 证号自增序（SYMFULL-000001）
KEY_CUR_BATCH = "当前批号"          # 最近一次封顶批号
CERT_TABLE = "满表证"
RESIDUE_DIR = "满表残证"           # 半写遗留残文件目录（数据目录下）

_CST = timezone(timedelta(hours=8))

GATE_DDL = f"""
CREATE TABLE IF NOT EXISTS {CERT_TABLE}(
  证号 TEXT PRIMARY KEY,
  批号 TEXT NOT NULL,
  世代 INTEGER NOT NULL,
  已用 INTEGER NOT NULL,
  上限 INTEGER NOT NULL,
  前证号 TEXT,
  状态 TEXT NOT NULL,
  残因 TEXT,
  件号 TEXT,
  时戳 TEXT NOT NULL,
  载荷 TEXT
);
"""


class 满表拒并Error(Exception):
    """满表闸失败闭信号；``错码`` 为钉死的败方错码，``水位`` 为同刻快照。"""

    def __init__(self, 错码: str, 水位: dict | None = None):
        super().__init__(错码)
        self.错码 = 错码
        self.水位 = 水位 or {}


def _底座DDL() -> str:
    """复用底座建表 DDL（元/目标匣/符号簿/…），延迟导入避循环。"""
    from app.seed import DDL
    return DDL


# ---------------------------------------------------------------- 料袋路径

def 料袋目录() -> Path:
    """满表工程袋/料袋 目录；可用环境变量 ``满表料袋目录`` 覆盖。"""
    默认 = Path(__file__).resolve().parents[4] / "满表工程袋" / "料袋"
    return Path(__import__("os").environ.get("满表料袋目录", str(默认)))


def 读料袋(袋名: str) -> dict:
    """按名读料袋规格：``sym_full_ok`` / ``sym_full_torn``。

    依次找 ``<料袋目录>/<袋名>.json``、``<料袋目录>/<袋名>/料袋.json``、
    或把袋名本身当路径。
    """
    import os

    candidates = [
        料袋目录() / f"{袋名}.json",
        料袋目录() / 袋名 / "料袋.json",
        Path(袋名),
    ]
    for p in candidates:
        try:
            if p.is_file():
                return json.loads(p.read_text(encoding="utf-8"))
        except OSError:
            continue
    raise FileNotFoundError(f"找不到满表料袋 {袋名!r}，已尝试: {[str(p) for p in candidates]}")


# ---------------------------------------------------------------- 元键工具

def _元取(con, 键: str, 默认=None):
    r = con.execute("SELECT 值 FROM 元 WHERE 键=?", (键,)).fetchone()
    return r["值"] if r is not None else 默认


def _元置(con, 键: str, 值) -> None:
    con.execute(
        "INSERT INTO 元(键,值) VALUES(?,?) "
        "ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (键, str(值)),
    )


def _下一整数(con, 键: str) -> int:
    n = int(_元取(con, 键, "0") or "0") + 1
    _元置(con, 键, n)
    return n


def _下一址(con) -> str:
    n = int(_元取(con, "下一址", "4096") or "4096")
    _元置(con, "下一址", n + 64)
    return hex(n)


def _now() -> str:
    return datetime.now(_CST).isoformat(timespec="seconds")


def 确保证表(con) -> None:
    con.execute(GATE_DDL)


def 初始化闸(con) -> None:
    """建底座表 + 满表证表，补齐本袋元键默认值（不覆盖已钉容量）。"""
    con.executescript(_底座DDL())
    con.executescript(GATE_DDL)
    if _元取(con, KEY_CAP) is None:
        _元置(con, KEY_CAP, DEFAULT_CAP)
    if _元取(con, KEY_GEN) is None:
        _元置(con, KEY_GEN, "1")
    for k in (KEY_BATCH_SEQ, KEY_CERT_SEQ):
        if _元取(con, k) is None:
            _元置(con, k, "0")
    if _元取(con, KEY_CUR_BATCH) is None:
        _元置(con, KEY_CUR_BATCH, "")
    if _元取(con, "半截脏") is None:
        _元置(con, "半截脏", "0")
    if _元取(con, "序号") is None:
        _元置(con, "序号", "0")
    if _元取(con, "下一址") is None:
        _元置(con, "下一址", "4096")
    con.commit()


def 钉上限(con, 上限: int) -> int:
    """显式钉容量（工程/播种用）。上限必须为正整数。"""
    上限 = int(上限)
    if 上限 < 1:
        raise ValueError("容量上限必须 >= 1")
    _元置(con, KEY_CAP, 上限)
    return 上限


# ---------------------------------------------------------------- 同源水位

def _读水位(con) -> dict:
    """纯读：唯一水位摘要。任何页面/接口都只能从这里取已用与上限。"""
    cap = int(_元取(con, KEY_CAP, str(DEFAULT_CAP)) or DEFAULT_CAP)
    used = con.execute(
        "SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'"
    ).fetchone()["c"]
    gen = int(_元取(con, KEY_GEN, "1") or "1")

    cert = con.execute(
        f"SELECT * FROM {CERT_TABLE} WHERE 状态='有效' "
        "ORDER BY rowid DESC LIMIT 1"
    ).fetchone()
    有效数 = con.execute(
        f"SELECT COUNT(*) c FROM {CERT_TABLE} WHERE 状态='有效'"
    ).fetchone()["c"]
    残数 = con.execute(
        f"SELECT COUNT(*) c FROM {CERT_TABLE} WHERE 状态='残'"
    ).fetchone()["c"]

    故障 = None
    if 残数:
        故障 = ERR_TORN
    elif used > cap:
        故障 = ERR_LEDGER  # 无证（或证不及）却符定上涨越过容量钉

    # 灯态：耗尽一律画“满表拒并”，任何情况下都不允许在耗尽时画可并。
    if used >= cap:
        灯态 = ERR_FULL_MERGE
    elif 残数:
        灯态 = ERR_TORN
    else:
        灯态 = "可并"

    批号 = cert["批号"] if cert is not None else (_元取(con, KEY_CUR_BATCH) or None)
    证号 = cert["证号"] if cert is not None else None

    return {
        "已用": used,
        "上限": cap,
        "余量": max(0, cap - used),
        "满表": used >= cap,
        "灯态": 灯态,
        "可并": 灯态 == "可并",
        "世代": gen,
        "批号": 批号,
        "证号": 证号,
        "证有无": cert is not None,
        "有效证数": 有效数,
        "残证数": 残数,
        "故障": 故障,
    }


def 水位摘要(con=None) -> dict:
    """链核位 / 链况览 / 前端水位条的唯一同源出口。"""
    自连 = con is None
    if 自连:
        con = connect()
    try:
        确保证表(con)
        return _读水位(con)
    finally:
        if 自连:
            con.close()


# ---------------------------------------------------------------- 证档/链

def 证档(con=None) -> dict:
    自连 = con is None
    if 自连:
        con = connect()
    try:
        确保证表(con)
        链 = [dict(r) for r in con.execute(
            f"SELECT * FROM {CERT_TABLE} ORDER BY rowid"
        ).fetchall()]
        最新 = next((c for c in reversed(链) if c["状态"] == "有效"), None)
        return {"最新": 最新, "链": 链}
    finally:
        if 自连:
            con.close()


def 验证链(con) -> dict:
    """验满表证号链（证据完整性，不参与闸判定）。"""
    rows = con.execute(
        f"SELECT 证号, 前证号, 状态 FROM {CERT_TABLE} ORDER BY rowid"
    ).fetchall()
    ids = {r["证号"] for r in rows}
    断链 = [r["证号"] for r in rows if r["前证号"] and r["前证号"] not in ids]
    前缀错 = [
        r["证号"] for r in rows
        if r["状态"] == "有效" and not r["证号"].startswith(CERT_PREFIX)
    ]
    return {"链长": len(rows), "断链": 断链, "前缀错": 前缀错,
            "ok": not 断链 and not 前缀错}


# ---------------------------------------------------------------- 料袋播种

def _清残文件() -> int:
    rdir = data_dir() / RESIDUE_DIR
    if rdir.exists():
        shutil.rmtree(rdir, ignore_errors=True)
    rdir.mkdir(parents=True, exist_ok=True)
    return 0


def 铺料袋(con, spec: dict) -> dict:
    """把一只料袋规格物化进给定连接的库（幂等：先清本袋所属账）。

    料袋自带：容量钉、世代/批号/证序、已定符号（seed 已用==上限）、
    一件待并目标件与待并符 stash、以及完整证（sym_full_ok）或半写残证
    （sym_full_torn，含截断载荷与 .half.json 残文件）。
    """
    con.executescript(_底座DDL())
    确保证表(con)

    # 整链归空到“料袋基准”，避免装袋串味（旁路批票串不进）。
    for t in ("目标匣", "符号簿", "重定位笺", "映像本", "段映轨", "装载谱", CERT_TABLE):
        con.execute(f"DELETE FROM {t}")
    _元置(con, "半截脏", "0")
    _元置(con, "序号", "0")
    _元置(con, "下一址", "4096")
    _清残文件()

    上限 = int(spec["上限"])
    _元置(con, KEY_CAP, 上限)
    _元置(con, KEY_GEN, str(spec.get("世代", 1)))
    _元置(con, KEY_BATCH_SEQ, str(spec.get("批序", 0)))
    _元置(con, KEY_CERT_SEQ, str(spec.get("证序", 0)))
    _元置(con, KEY_CUR_BATCH, spec.get("批号", ""))

    for s in spec.get("符号", []):
        con.execute(
            "INSERT INTO 符号簿(符号,名文,件号,址值,态) VALUES(?,?,?,?, '定')",
            (s["符号"], s.get("名文", s["符号"]), s["件号"],
             s.get("址值", _下一址(con))),
        )

    stash: dict[str, list] = {}
    pend = spec.get("待并件")
    if pend:
        con.execute(
            "INSERT INTO 目标匣(件号,件名,架构文,态) VALUES(?,?,?, '入')",
            (pend["件号"], pend["件名"], pend.get("架构文", "amd64")),
        )
        stash[pend["件号"]] = list(pend.get("符号", []))
    con.execute(
        "INSERT INTO 元(键,值) VALUES('待并符',?) "
        "ON CONFLICT(键) DO UPDATE SET 值=excluded.值",
        (json.dumps(stash, ensure_ascii=False),),
    )

    证 = spec.get("证")
    if 证:
        con.execute(
            f"INSERT INTO {CERT_TABLE}"
            "(证号,批号,世代,已用,上限,前证号,状态,残因,件号,时戳,载荷)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (证["证号"], 证["批号"], int(证["世代"]), int(证["已用"]),
             int(证["上限"]), 证.get("前证号"), 证.get("状态", "有效"),
             证.get("残因"), 证.get("件号"),
             证.get("时戳", _now()), 证.get("载荷")),
        )

    残 = spec.get("残证")
    if 残:
        con.execute(
            f"INSERT INTO {CERT_TABLE}"
            "(证号,批号,世代,已用,上限,前证号,状态,残因,件号,时戳,载荷)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            (残["证号"], 残["批号"], int(残["世代"]), int(残["已用"]),
             int(残["上限"]), 残.get("前证号"), "残",
             残.get("残因", "半写残证"), 残.get("件号"),
             残.get("时戳", _now()), 残.get("载荷", "")),
        )
        残文件名 = 残.get("残文件")
        if 残文件名:
            rdir = data_dir() / RESIDUE_DIR
            rdir.mkdir(parents=True, exist_ok=True)
            (rdir / 残文件名).write_text(
                残.get("残文件内容", 残.get("载荷", "")), encoding="utf-8")

    con.commit()
    return {"袋名": spec.get("袋名"), "已用": len(spec.get("符号", [])), "上限": 上限}


def 播种料袋(袋名: str, con=None) -> dict:
    """读料袋 JSON 并物化；con 缺省则自建连接（测试/脚本/接口通用）。"""
    spec = 读料袋(袋名)
    自连 = con is None
    if 自连:
        con = connect()
    try:
        return 铺料袋(con, spec)
    finally:
        if 自连:
            con.close()


# ---------------------------------------------------------------- 闸：判定 + 同刻落证

def 闸前验容(con, 符号名: list[str]) -> dict:
    """满表闸唯一判定点。必须在归并写符号之前调用。

    以 ``BEGIN IMMEDIATE`` 持有 SQLite 写锁，把“数已用 / 算新增 / 判顶”
    压在同一临界区：真双线程交错对撞时，后来者在锁释放后重数，必败闭。

    成功返回闸票（事务保持打开，调用方继续写符号/笺并最终 commit）；
    失败回滚并抛 ``满表拒并Error``（错码钉死 ``满表仍并`` 或 ``满表证残``）。
    """
    con.execute("PRAGMA busy_timeout=8000")
    con.execute("BEGIN IMMEDIATE")
    try:
        残数 = con.execute(
            f"SELECT COUNT(*) c FROM {CERT_TABLE} WHERE 状态='残'"
        ).fetchone()["c"]
        if 残数:
            水 = _读水位(con)
            con.rollback()
            raise 满表拒并Error(ERR_TORN, 水)

        cap = int(_元取(con, KEY_CAP, str(DEFAULT_CAP)) or DEFAULT_CAP)
        used = con.execute(
            "SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'"
        ).fetchone()["c"]
        existing = {r[0] for r in con.execute("SELECT 符号 FROM 符号簿")}

        新增: list[str] = []
        for n in 符号名 or []:
            if not n:
                continue
            if n in existing or n in 新增:
                continue
            新增.append(n)

        if used + len(新增) > cap:
            水 = _读水位(con)
            con.rollback()
            raise 满表拒并Error(ERR_FULL_MERGE, 水)

        return {
            "世代": int(_元取(con, KEY_GEN, "1") or "1"),
            "已用前": used,
            "上限": cap,
            "新增": 新增,
        }
    except 满表拒并Error:
        raise
    except Exception:
        con.rollback()
        raise


def 闸后落证(con, 票: dict, 件号: str | None) -> dict | None:
    """符号行写入后、事务提交前调用：本次归并恰好把表填到顶，则在**同一
    事务**里签发满表证并推进世代（归并与满表证同刻成败）。

    只在“由未满到满”的跨越时刻发证；已满状态的零新增归并不重复发证。
    """
    used = con.execute(
        "SELECT COUNT(*) c FROM 符号簿 WHERE 态='定'"
    ).fetchone()["c"]
    cap = int(票["上限"])
    if not (used == cap and 票["已用前"] < cap):
        return None

    seq = _下一整数(con, KEY_CERT_SEQ)
    证号 = f"{CERT_PREFIX}{seq:06d}"
    批序 = _下一整数(con, KEY_BATCH_SEQ)
    批号 = f"批-{批序:04d}"
    gen = int(票["世代"])

    prev = con.execute(
        f"SELECT 证号 FROM {CERT_TABLE} ORDER BY rowid DESC LIMIT 1"
    ).fetchone()
    前证号 = prev["证号"] if prev is not None else None
    ts = _now()
    载荷 = json.dumps(
        {"证号": 证号, "批号": 批号, "世代": gen, "已用": used,
         "上限": cap, "件号": 件号, "前证号": 前证号},
        ensure_ascii=False,
    )
    con.execute(
        f"INSERT INTO {CERT_TABLE}"
        "(证号,批号,世代,已用,上限,前证号,状态,残因,件号,时戳,载荷)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (证号, 批号, gen, used, cap, 前证号, "有效", None, 件号, ts, 载荷),
    )
    # 封顶即闭合本世代：下一世代从满表开始；废符再开新世代。
    _元置(con, KEY_GEN, gen + 1)
    _元置(con, KEY_CUR_BATCH, 批号)
    return {
        "证号": 证号, "批号": 批号, "世代": gen, "已用": used,
        "上限": cap, "前证号": 前证号, "状态": "有效", "时戳": ts,
    }


# ---------------------------------------------------------------- 废符

def 废符号(con, 符号名: str | None = None) -> dict:
    """废一个已定符（态 定→废，行保留作 tombstone）。

    若它正是当前有效满表证所封之顶，则在同一事务把旧证置 ``作废``、
    推进世代——满表键（旧证号/旧世代）与废符后键（新世代/新证）拆开，
    旧证仍留证链可翻。调用方负责 commit。
    """
    确保证表(con)
    if 符号名:
        row = con.execute(
            "SELECT * FROM 符号簿 WHERE 符号=?", (符号名,)
        ).fetchone()
    else:
        row = con.execute(
            "SELECT * FROM 符号簿 WHERE 态='定' ORDER BY rowid DESC LIMIT 1"
        ).fetchone()
    if row is None:
        return {"ok": False, "错码": "无已定符可废"}
    if row["态"] != "定":
        return {"ok": False, "错码": "符非已定", "态": row["态"]}

    con.execute("UPDATE 符号簿 SET 态='废' WHERE 符号=?", (row["符号"],))

    旧证 = con.execute(
        f"SELECT * FROM {CERT_TABLE} WHERE 状态='有效' ORDER BY rowid DESC LIMIT 1"
    ).fetchone()
    旧证号 = None
    if 旧证 is not None:
        con.execute(
            f"UPDATE {CERT_TABLE} SET 状态='作废', 残因=? WHERE 证号=?",
            (f"废符 {row['符号']} 后开新世代", 旧证["证号"]),
        )
        gen = int(_元取(con, KEY_GEN, "1") or "1")
        _元置(con, KEY_GEN, gen + 1)
        旧证号 = 旧证["证号"]

    return {"ok": True, "废符": row["符号"], "旧证号": 旧证号,
            "水位": _读水位(con)}


# ---------------------------------------------------------------- 灌满（手测）

def 灌满到顶(con) -> dict:
    """用确定性灌顶符把符号簿补到容量钉上限，并走同一套闸+同刻落证。"""
    确保证表(con)
    水 = _读水位(con)
    used, cap = 水["已用"], 水["上限"]
    if used >= cap:
        return {"灌满数": 0, "已满": True, "证号": 水["证号"], "水位": 水}
    need = cap - used
    names = [f"灌顶符_{used + i + 1:02d}" for i in range(need)]
    票 = 闸前验容(con, names)
    for name in 票["新增"]:
        con.execute(
            "INSERT INTO 符号簿(符号,名文,件号,址值,态) VALUES(?,?,?,?, '定')",
            (name, name, "灌满", _下一址(con)),
        )
    证 = 闸后落证(con, 票, "灌满")
    return {"灌满数": len(票["新增"]), "已满": True, "证": 证,
            "水位": _读水位(con)}


# ---------------------------------------------------------------- 半写残证 / 残清

def 注入半写残证(con) -> dict:
    """模拟一次“满表证写到一半”的拉起前残态：残行 + 截断载荷 + .half 文件。

    只造残证证据，绝不增改符号簿已定数（禁假抬定）。调用方负责 commit。
    """
    确保证表(con)
    seq = _下一整数(con, KEY_CERT_SEQ)
    证号 = f"{CERT_PREFIX}{seq:06d}"
    批号 = _元取(con, KEY_CUR_BATCH) or f"批-{_下一整数(con, KEY_BATCH_SEQ):04d}"
    完整 = json.dumps(
        {"证号": 证号, "批号": 批号, "已用": _读水位(con)["已用"],
         "上限": int(_元取(con, KEY_CAP, str(DEFAULT_CAP))),
         "链": "SYMFULL-"},
        ensure_ascii=False,
    )
    残载荷 = 完整[: max(12, len(完整) // 2)]  # 人为截断的半写载荷
    con.execute(
        f"INSERT INTO {CERT_TABLE}"
        "(证号,批号,世代,已用,上限,前证号,状态,残因,件号,时戳,载荷)"
        " VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (证号, 批号, int(_元取(con, KEY_GEN, "1") or "1"),
         _读水位(con)["已用"], int(_元取(con, KEY_CAP, str(DEFAULT_CAP))),
         None, "残", "半写：证载荷截断、证档未落全", "半写注入",
         _now(), 残载荷),
    )
    rdir = data_dir() / RESIDUE_DIR
    rdir.mkdir(parents=True, exist_ok=True)
    残文件 = f"{证号}.half.json"
    (rdir / 残文件).write_text(残载荷, encoding="utf-8")
    return {"残证号": 证号, "残文件": str(rdir / 残文件)}


def 检残(con=None) -> dict:
    自连 = con is None
    if 自连:
        con = connect()
    try:
        确保证表(con)
        残证行 = [dict(r) for r in con.execute(
            f"SELECT 证号,批号,状态,残因 FROM {CERT_TABLE} WHERE 状态='残' ORDER BY rowid"
        ).fetchall()]
        rdir = data_dir() / RESIDUE_DIR
        残文件 = sorted(p.name for p in rdir.glob("*.half.json")) if rdir.exists() else []
        return {"残证行": 残证行, "残文件": 残文件}
    finally:
        if 自连:
            con.close()


def 残清残证(con) -> dict:
    """清掉半写残证行与残文件；不动符号簿、不动序号（禁假抬定的反向保证）。

    返回 ``回空``：无有效证且无残证。调用方负责 commit。
    """
    确保证表(con)
    残行 = con.execute(
        f"SELECT 证号 FROM {CERT_TABLE} WHERE 状态='残'"
    ).fetchall()
    清掉残证 = len(残行)
    con.execute(f"DELETE FROM {CERT_TABLE} WHERE 状态='残'")

    rdir = data_dir() / RESIDUE_DIR
    清掉残文件: list[str] = []
    if rdir.exists():
        for p in sorted(rdir.glob("*.half.json")):
            p.unlink()
            清掉残文件.append(p.name)

    有效数 = con.execute(
        f"SELECT COUNT(*) c FROM {CERT_TABLE} WHERE 状态='有效'"
    ).fetchone()["c"]
    残数 = con.execute(
        f"SELECT COUNT(*) c FROM {CERT_TABLE} WHERE 状态='残'"
    ).fetchone()["c"]
    水 = _读水位(con)
    return {
        "清掉残证": 清掉残证,
        "清掉残文件": len(清掉残文件),
        "残文件名": 清掉残文件,
        "有效证数": 有效数,
        "残证余": 残数,
        "回空": 有效数 == 0 and 残数 == 0,
        "水位": 水,
    }


def 拉起对账(con=None) -> dict:
    """满表半写拉起后的诚实对账：只读，绝不补造符号/证数。"""
    自连 = con is None
    if 自连:
        con = connect()
    try:
        水 = 水位摘要(con)
        残 = 检残(con)
        链 = 验证链(con)
        if 残["残证行"] or 残["残文件"]:
            结论 = "检出半写残证：先残清回空，闸在残清前失败闭"
        elif 水["故障"] == ERR_LEDGER:
            结论 = "证账不符：无证却符定上涨越过容量钉，按错失败闭"
        elif 水["满表"] and not 水["证有无"]:
            结论 = "已用等于上限但无有效满表证：容量钉仍拒并（无证再并红）"
        else:
            结论 = "对账一致"
        return {"水位": 水, "残": 残, "证链": 链, "结论": 结论}
    finally:
        if 自连:
            con.close()


def 清空证档(con) -> dict:
    """工程测试用：删尽满表证（保留符号簿与容量钉），造“无证满表”。"""
    确保证表(con)
    n = con.execute(f"SELECT COUNT(*) c FROM {CERT_TABLE}").fetchone()["c"]
    con.execute(f"DELETE FROM {CERT_TABLE}")
    return {"删掉证": n, "水位": _读水位(con)}


def 清闸账(con, 重置钉: bool = True) -> None:
    """链面清匣时把满表闸账归位（容量钉默认重置为 DEFAULT_CAP）。"""
    确保证表(con)
    con.execute(f"DELETE FROM {CERT_TABLE}")
    for k, v in (
        (KEY_GEN, "1"), (KEY_BATCH_SEQ, "0"),
        (KEY_CERT_SEQ, "0"), (KEY_CUR_BATCH, ""),
    ):
        _元置(con, k, v)
    if 重置钉:
        _元置(con, KEY_CAP, str(DEFAULT_CAP))
    _清残文件()
