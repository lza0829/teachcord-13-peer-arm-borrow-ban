"""示教器租约独占门（pendant_lease_gate）——租斥切口。

口径钉死（题面逐句落实）：

1. 同一臂同一时刻只许一份有效租约；两台示教器（甲器/乙器）同抢同一臂，
   败方必须收到固定「租约互斥」拒包，活租约徽始终为一，绝不能跳成二。
2. 租约证只留一条通道：本门默认走「示教器侧持租契」——契约证材只落在
   ``器租契`` 表；``臂租位`` 只是臂占用位的独占锁指针，不存证材。
   另支持 ``证通道='臂占用位侧'`` 的单通道写法（证材落在臂租位.证摘要）。
   同一租约两侧并记证材即判 ``双通道并记``（错），核证不得假绿。
3. 承租与证写入同一事务：同成败。故障注入可在证写入前制造崩溃点，
   事务回滚后租约位与租约证都不得残留。
4. 半写（崩溃残留 ``臂租位.态='半写'``）在拉起恢复时回滚；半写行不计活租约，
   恢复后不得出现「假双租」。
5. 邻臂租约票绑定臂号，跨臂验票一律 ``租约票串臂`` 拒绝，票禁串。
6. 租约徽/列表面板的数字一律由后端核证结果给出，前端不得加减。

本模块只写自己的租约表与流水；关节态仍由 ``教索栈`` 主写，
录点链、传感册只作旁听对齐，本门不改写它们。
"""
from __future__ import annotations

import hashlib
import json
import os
import secrets
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

门版本 = "pendant-lease-gate-1.0"

# ---- 租斥口径常量 -------------------------------------------------------
前缀_租斥 = "租斥"
错码_互斥 = "租约互斥"
错码_串臂 = "租约票串臂"
错码_无证 = "租约证缺失"
错码_双通道 = "双通道并记"
错码_未租 = "该臂无有效租约"
错码_未登记 = "臂号未登记"
错码_不可租 = "臂不可租"
错码_证不符 = "租约证摘要不符"

#: 双器拒包的固定文案（任何同臂双抢败方都必须原样携带）。
固定互斥文案 = "租斥：租约互斥——同一臂同一时刻只许一份有效租约"

甲器 = "甲器"
乙器 = "乙器"
合法器号 = (甲器, 乙器)
臂甲 = "臂甲"
臂乙 = "臂乙"

通道_示教器侧 = "示教器侧"
通道_臂位侧 = "臂占用位侧"
合法通道 = (通道_示教器侧, 通道_臂位侧)

态_活 = "活"
态_半写 = "半写"
态_持契 = "持"
态_废 = "废"
态_回滚 = "回滚"
态_释放 = "释放"

#: 进程内写锁：真双线程同进程对撞时，检查-写入临界区串行化；
#: 跨进程再由 ``BEGIN IMMEDIATE`` 与主键唯一约束兜底，败方失败闭合。
_写锁 = threading.RLock()


class 租斥故障(RuntimeError):
    """验收用故障注入：模拟承租途中进程崩溃。"""


# ---- 连接与 DDL ---------------------------------------------------------
def 默认数据目录() -> Path:
    env = os.environ.get("数据目录")
    if env:
        return Path(env)
    # 本文件位于 backend/app/modules/pendant_lease_gate.py → backend/ 为 parents[2]
    return Path(__file__).resolve().parents[2] / "data"


def 开连接(数据目录: str | Path | None = None) -> sqlite3.Connection:
    """开一个指向 ``教索.db`` 的连接（与 app.db 同库同文件名）。"""
    d = Path(数据目录) if 数据目录 is not None else 默认数据目录()
    d.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(str(d / "教索.db"), timeout=10.0)
    c.row_factory = sqlite3.Row
    c.execute("PRAGMA foreign_keys = ON")
    c.execute("PRAGMA busy_timeout = 10000")
    return c


DDL = """
CREATE TABLE IF NOT EXISTS 租臂册 (
  臂号 TEXT PRIMARY KEY,
  名 TEXT NOT NULL,
  可租 INTEGER NOT NULL DEFAULT 1,
  序 INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS 臂租位 (
  臂号 TEXT PRIMARY KEY,
  契号 TEXT NOT NULL UNIQUE,
  器号 TEXT NOT NULL,
  通道 TEXT NOT NULL,
  证摘要 TEXT,
  态 TEXT NOT NULL,
  立契时 REAL NOT NULL,
  半写因由 TEXT
);
CREATE TABLE IF NOT EXISTS 器租契 (
  契号 TEXT PRIMARY KEY,
  臂号 TEXT NOT NULL,
  器号 TEXT NOT NULL,
  证摘要 TEXT NOT NULL,
  通道 TEXT NOT NULL,
  态 TEXT NOT NULL,
  立契时 REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS 器态簿 (
  器号 TEXT NOT NULL,
  臂号 TEXT NOT NULL,
  态 TEXT NOT NULL,
  契号 TEXT,
  更新时 REAL NOT NULL,
  PRIMARY KEY (器号, 臂号)
);
CREATE TABLE IF NOT EXISTS 租契流水 (
  流水号 TEXT PRIMARY KEY,
  时 REAL NOT NULL,
  动作 TEXT NOT NULL,
  臂号 TEXT,
  器号 TEXT,
  契号 TEXT,
  结果 TEXT NOT NULL,
  租斥号 TEXT,
  文案 TEXT,
  明细 TEXT
);
"""


def 初始化(c: sqlite3.Connection) -> None:
    """建租约全套表（幂等）。"""
    c.executescript(DDL)
    c.commit()


# ---- 基础工具 -----------------------------------------------------------
def _now() -> float:
    return time.time()


def _摘要(文本: str) -> str:
    return hashlib.sha256(文本.encode("utf-8")).hexdigest()


def _租斥号(错码: str) -> str:
    return f"{前缀_租斥}/{错码}"


def _流水号() -> str:
    return f"流-{int(_now() * 1000)}-{secrets.token_hex(3)}"


def _契号(臂号: str, 器号: str) -> str:
    return f"租契-{臂号}-{器号}-{int(_now() * 1000)}-{secrets.token_hex(2)}"


def _契证摘要(臂号: str, 器号: str, 契号: str, 立契时: float, 通道: str) -> str:
    基底 = f"teachcord-pendant-lease|{门版本}|{臂号}|{器号}|{契号}|{立契时:.6f}|{通道}"
    return _摘要(基底)


def _记流水(
    c: sqlite3.Connection,
    动作: str,
    结果: str,
    *,
    臂号: str | None = None,
    器号: str | None = None,
    契号: str | None = None,
    错码: str | None = None,
    文案: str | None = None,
    明细: Any = None,
) -> None:
    c.execute(
        "INSERT INTO 租契流水(流水号,时,动作,臂号,器号,契号,结果,租斥号,文案,明细)"
        " VALUES(?,?,?,?,?,?,?,?,?,?)",
        (
            _流水号(),
            _now(),
            动作,
            臂号,
            器号,
            契号,
            结果,
            _租斥号(错码) if 错码 else None,
            文案,
            json.dumps(明细, ensure_ascii=False) if 明细 is not None else None,
        ),
    )


def _upsert器态(c, 器号: str, 臂号: str, 态: str, 契号: str | None) -> None:
    c.execute(
        "INSERT INTO 器态簿(器号,臂号,态,契号,更新时) VALUES(?,?,?,?,?)"
        " ON CONFLICT(器号,臂号) DO UPDATE SET 态=excluded.态, 契号=excluded.契号,"
        " 更新时=excluded.更新时",
        (器号, 臂号, 态, 契号, _now()),
    )


def _器态(c: sqlite3.Connection, 器号: str, 臂号: str) -> str:
    row = c.execute(
        "SELECT 态 FROM 器态簿 WHERE 器号=? AND 臂号=?", (器号, 臂号)
    ).fetchone()
    return row["态"] if row else "空闲"


def 播种臂册(c: sqlite3.Connection, 预置路径: str | Path | None = None) -> dict:
    """播种可租臂册；题面钉死 ``臂甲可租``。

    优先读 fixtures/预置臂.json（[{"臂号":"臂甲","名":"主臂"}, ...]），
    读不到时用内置臂甲/臂乙。臂甲一律置为可租。
    """
    候选: list[dict[str, Any]] = []
    路径 = Path(预置路径) if 预置路径 else (
        Path(__file__).resolve().parents[3] / "fixtures" / "预置臂.json"
    )
    try:
        data = json.loads(路径.read_text(encoding="utf-8"))
        if isinstance(data, list):
            候选 = [x for x in data if isinstance(x, dict) and x.get("臂号")]
    except (OSError, ValueError):
        候选 = []
    if not 候选:
        候选 = [
            {"臂号": 臂甲, "名": "主臂", "可租": 1},
            {"臂号": 臂乙, "名": "辅臂", "可租": 1},
        ]
    for i, x in enumerate(候选):
        臂号 = str(x["臂号"])
        名 = str(x.get("名") or 臂号)
        可租 = 1 if x.get("可租", 1) in (True, 1, "1", "是") else 0
        if 臂号 == 臂甲:
            可租 = 1  # 题面：seed 臂甲可租
        c.execute(
            "INSERT INTO 租臂册(臂号,名,可租,序) VALUES(?,?,?,?)"
            " ON CONFLICT(臂号) DO UPDATE SET 名=excluded.名, 可租=excluded.可租, 序=excluded.序",
            (臂号, 名, 可租, i),
        )
    c.commit()
    return {"ok": True, "臂册": [dict(r) for r in c.execute("SELECT 臂号,名,可租,序 FROM 租臂册 ORDER BY 序,臂号")]}


def 臂可租(c: sqlite3.Connection, 臂号: str) -> bool:
    row = c.execute("SELECT 可租 FROM 租臂册 WHERE 臂号=?", (臂号,)).fetchone()
    return bool(row and row["可租"] == 1)


def 登记臂(c: sqlite3.Connection, 臂号: str, 名: str = "", 可租: bool = True) -> dict:
    """验收/脚本可用：补登一条臂册。"""
    c.execute(
        "INSERT INTO 租臂册(臂号,名,可租,序) VALUES(?,?,?,COALESCE((SELECT MAX(序)+1 FROM 租臂册),0))"
        " ON CONFLICT(臂号) DO UPDATE SET 名=excluded.名, 可租=excluded.可租",
        (臂号, 名 or 臂号, 1 if 可租 else 0),
    )
    c.commit()
    return {"ok": True, "臂号": 臂号, "可租": 1 if 可租 else 0}


# ---- 核证 ---------------------------------------------------------------
def _核证行(c: sqlite3.Connection, slot: sqlite3.Row) -> dict[str, Any]:
    """按单通道口径核验一条活臂租位的租约证。返回 {ok, 通道, 证摘要, 错码, 文案}。"""
    臂号 = slot["臂号"]
    契号 = slot["契号"]
    器号 = slot["器号"]
    通道 = slot["通道"] or 通道_示教器侧
    if 通道 == 通道_示教器侧:
        契 = c.execute(
            "SELECT * FROM 器租契 WHERE 契号=? AND 态=?", (契号, 态_持契)
        ).fetchone()
        if 契 is None:
            return {"ok": False, "错码": 错码_无证, "通道": 通道,
                    "文案": f"租斥：{臂号} 活租位 {契号} 核不到示教器侧租契，无证假绿即错。"}
        期望 = _契证摘要(臂号, 器号, 契号, 契["立契时"], 通道)
        if 契["证摘要"] != 期望 or slot["证摘要"] is not None:
            # slot 上若也带证材，等于臂位侧并记 → 双通道
            if slot["证摘要"] is not None:
                return {"ok": False, "错码": 错码_双通道, "通道": 通道,
                        "文案": f"租斥：{契号} 同时在示教器侧与臂占用位侧记证，双通道并记即错。"}
            return {"ok": False, "错码": 错码_证不符, "通道": 通道, "文案": "租斥：租约证摘要不符。"}
        return {"ok": True, "通道": 通道, "证摘要": 契["证摘要"], "立契时": 契["立契时"]}
    if 通道 == 通道_臂位侧:
        期望 = _契证摘要(臂号, 器号, 契号, slot["立契时"], 通道)
        有侧契 = c.execute("SELECT 1 FROM 器租契 WHERE 契号=?", (契号,)).fetchone()
        if 有侧契 is not None or not slot["证摘要"]:
            return {"ok": False,
                    "错码": 错码_双通道 if 有侧契 is not None else 错码_无证,
                    "通道": 通道,
                    "文案": ("租斥：租约证在臂位侧与示教器侧双通道并记，即错。"
                            if 有侧契 is not None else
                            f"租斥：{臂号} 臂占用位侧租约证摘要缺失，核证不过。")}
        if slot["证摘要"] != 期望:
            return {"ok": False, "错码": 错码_证不符, "通道": 通道, "文案": "租斥：臂位侧租约证摘要不符。"}
        return {"ok": True, "通道": 通道, "证摘要": slot["证摘要"], "立契时": slot["立契时"]}
    return {"ok": False, "错码": 错码_无证, "通道": 通道, "文案": f"租斥：未知证通道 {通道!r}。"}


def 查双通道并记(c: sqlite3.Connection) -> list[dict[str, Any]]:
    """扫描同一契号在两条通道都留证材的违规。"""
    问题: list[dict[str, Any]] = []
    rows = c.execute(
        "SELECT s.契号 AS 契号, s.臂号 AS 臂号 FROM 臂租位 s"
        " JOIN 器租契 q ON q.契号 = s.契号"
        " WHERE s.证摘要 IS NOT NULL"
    ).fetchall()
    for r in rows:
        问题.append({"契号": r["契号"], "臂号": r["臂号"], "错码": 错码_双通道})
    return 问题


def 活租约数(c: sqlite3.Connection, 臂号: str | None = None) -> int:
    """活租约（态='活'）计数；半写/回滚/释放不计。"""
    if 臂号 is None:
        return c.execute("SELECT COUNT(*) FROM 臂租位 WHERE 态=?", (态_活,)).fetchone()[0]
    return c.execute(
        "SELECT COUNT(*) FROM 臂租位 WHERE 臂号=? AND 态=?", (臂号, 态_活)
    ).fetchone()[0]


def 读租约证(c: sqlite3.Connection, 臂号: str | None = None, 契号: str | None = None) -> dict[str, Any]:
    """读租约证并按单通道口径核证。可按臂号或契号读。"""
    if 契号 is not None:
        slot = c.execute("SELECT * FROM 臂租位 WHERE 契号=?", (契号,)).fetchone()
    elif 臂号 is not None:
        slot = c.execute(
            "SELECT * FROM 臂租位 WHERE 臂号=? AND 态=?", (臂号, 态_活)
        ).fetchone()
    else:
        return {"ok": False, "错码": 错码_未租, "文案": "租斥：须指定臂号或契号。", "租约证有无": "无"}
    if slot is None or slot["态"] != 态_活:
        return {"ok": False, "臂号": 臂号, "契号": 契号, "错码": 错码_未租,
                "前缀": 前缀_租斥, "租斥号": _租斥号(错码_未租),
                "文案": f"租斥：{臂号 or 契号} 无有效租约，租约证不存在。",
                "租约证有无": "无"}
    核 = _核证行(c, slot)
    out: dict[str, Any] = {
        "ok": bool(核["ok"]),
        "臂号": slot["臂号"],
        "器号": slot["器号"],
        "契号": slot["契号"],
        "通道": 核["通道"],
        "租约证有无": "有" if 核["ok"] else "无",
        "证摘要": 核.get("证摘要"),
        "核证": "通过" if 核["ok"] else "不过",
    }
    if not 核["ok"]:
        out.update({"错码": 核["错码"], "前缀": 前缀_租斥, "租斥号": _租斥号(核["错码"]), "文案": 核["文案"]})
    return out


def 验票(c: sqlite3.Connection, 契号: str, 目标臂号: str) -> dict[str, Any]:
    """邻臂对照：把一张租契票拿到目标臂上验，票臂不符即串臂拒绝。"""
    契 = c.execute("SELECT * FROM 器租契 WHERE 契号=?", (契号,)).fetchone()
    if 契 is None:
        slot = c.execute("SELECT * FROM 臂租位 WHERE 契号=?", (契号,)).fetchone()
        票臂 = slot["臂号"] if slot else None
    else:
        票臂 = 契["臂号"]
    if 票臂 is None:
        return {"ok": False, "错码": 错码_无证, "前缀": 前缀_租斥,
                "租斥号": _租斥号(错码_无证), "文案": f"租斥：租契票 {契号} 不存在。"}
    if 票臂 != 目标臂号:
        return {"ok": False, "错码": 错码_串臂, "前缀": 前缀_租斥,
                "租斥号": _租斥号(错码_串臂), "契号": 契号,
                "票臂号": 票臂, "目标臂号": 目标臂号,
                "文案": f"租斥：租约票串臂——契号 {契号} 绑定 {票臂}，不得用于 {目标臂号}。"}
    证 = 读租约证(c, 契号=契号)
    证["票臂号"] = 票臂
    证["目标臂号"] = 目标臂号
    return 证


# ---- 承租（核心独占）-----------------------------------------------------
def _互斥拒包(c: sqlite3.Connection, 臂号: str, 器号: str, 活: sqlite3.Row) -> dict[str, Any]:
    """构造并落账「双器拒包」：固定租约互斥文案。"""
    _upsert器态(c, 器号, 臂号, "对撞被拒", None)
    _记流水(
        c, "双器对撞", "拒:租约互斥", 臂号=臂号, 器号=器号, 契号=活["契号"],
        错码=错码_互斥, 文案=固定互斥文案,
        明细={"已有器号": 活["器号"], "已有契号": 活["契号"]},
    )
    return {
        "ok": False,
        "臂号": 臂号,
        "器号": 器号,
        "错码": 错码_互斥,
        "前缀": 前缀_租斥,
        "租斥号": _租斥号(错码_互斥),
        "文案": 固定互斥文案,
        "拒包": "租约互斥",
        "已有器号": 活["器号"],
        "已有契号": 活["契号"],
        "活租约": 活租约数(c, 臂号),
        "租约证有无": "有",
    }


def 承租(
    c: sqlite3.Connection,
    臂号: str = 臂甲,
    器号: str = 甲器,
    *,
    证通道: str = 通道_示教器侧,
    故障注入: str | None = None,
) -> dict[str, Any]:
    """示教器承租某臂租约（甲器/乙器共用内核，入口函数拆开）。

    成功返回 ``ok=True`` 与租契票；同臂已有活租约则返回固定互斥拒包
    （``ok=False``，不抛异常，便于双器对撞脚本逐线程收包）。
    ``故障注入='证写前'`` 会在臂位写入后、证写入前抛出 ``租斥故障`` 并回滚，
    用于验证「承租与证写入同成败」。
    """
    if 器号 not in 合法器号:
        raise ValueError(f"未知示教器入口:{器号}（只许 {甲器}/{乙器}）")
    if 证通道 not in 合法通道:
        raise ValueError(f"未知租约证通道:{证通道}")
    if not 臂可租(c, 臂号):
        已登记 = c.execute("SELECT 1 FROM 租臂册 WHERE 臂号=?", (臂号,)).fetchone()
        错码 = 错码_不可租 if 已登记 else 错码_未登记
        return {"ok": False, "臂号": 臂号, "器号": 器号, "错码": 错码,
                "前缀": 前缀_租斥, "租斥号": _租斥号(错码),
                "文案": f"租斥：{臂号} 未开放承租（{错码}）。"}

    with _写锁:
        try:
            c.execute("BEGIN IMMEDIATE")
        except sqlite3.OperationalError:
            # 调用方连接上已有事务时，沿用之（临界区仍由进程锁保护）。
            pass
        try:
            活 = c.execute(
                "SELECT 臂号,契号,器号,通道,证摘要 FROM 臂租位 WHERE 臂号=? AND 态=?",
                (臂号, 态_活),
            ).fetchone()
            if 活 is not None:
                # 拒包落账（器态簿 + 租契流水）与判定同事务提交
                包 = _互斥拒包(c, 臂号, 器号, 活)
                c.commit()
                return 包

            ts = _now()
            契号 = _契号(臂号, 器号)
            摘要 = _契证摘要(臂号, 器号, 契号, ts, 证通道)

            # 第一笔写：臂占用位（独占锁指针；臂位侧通道时同时在此留证材）
            c.execute(
                "INSERT INTO 臂租位(臂号,契号,器号,通道,证摘要,态,立契时,半写因由)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (臂号, 契号, 器号, 证通道,
                 摘要 if 证通道 == 通道_臂位侧 else None,
                 态_活, ts, None),
            )

            # 故障点：模拟「租约位已落、租约证未写」的进程崩溃
            if 故障注入 == "证写前":
                raise 租斥故障(f"故障注入：{臂号} 承租途中、租约证写入前崩溃（{契号}）")

            # 第二笔写：租约证。示教器侧通道 → 器租契；臂位侧通道 → 已在臂租位留证。
            if 证通道 == 通道_示教器侧:
                c.execute(
                    "INSERT INTO 器租契(契号,臂号,器号,证摘要,通道,态,立契时)"
                    " VALUES(?,?,?,?,?,?,?)",
                    (契号, 臂号, 器号, 摘要, 通道_示教器侧, 态_持契, ts),
                )

            _upsert器态(c, 器号, 臂号, "承租中", 契号)
            _记流水(
                c, f"{器号}承租", "成", 臂号=臂号, 器号=器号, 契号=契号,
                文案=f"承租成功：{器号}持租契 {契号} 租 {臂号}，租约证仅走{证通道}一条通道。",
                明细={"证通道": 证通道, "证摘要": 摘要},
            )
            c.commit()
        except 租斥故障:
            c.rollback()
            raise
        except Exception:
            c.rollback()
            raise

    return {
        "ok": True,
        "臂号": 臂号,
        "器号": 器号,
        "契号": 契号,
        "证摘要": 摘要,
        "证通道": 证通道,
        "租约证有无": "有",
        "核证": "通过",
        "活租约": 1,
        "前缀": None,
        "文案": f"承租成功：{器号} 取得 {臂号} 唯一租约，租约证 {契号}（{证通道}）。",
    }


def 甲器承租(c: sqlite3.Connection, 臂号: str = 臂甲, **kw: Any) -> dict[str, Any]:
    """甲器入口（与乙器入口拆开的独立入口）。"""
    return 承租(c, 臂号, 甲器, **kw)


def 乙器承租(c: sqlite3.Connection, 臂号: str = 臂甲, **kw: Any) -> dict[str, Any]:
    """乙器入口（与甲器入口拆开的独立入口；对撞败方走固定互斥拒包）。"""
    return 承租(c, 臂号, 乙器, **kw)


# ---- 半写制造与拉起恢复 --------------------------------------------------
def 制造半写(
    c: sqlite3.Connection,
    臂号: str = 臂甲,
    器号: str = 甲器,
    *,
    因由: str = "验收夹具：模拟租约位已写、租约证未写的崩溃残留",
) -> dict[str, Any]:
    """故障夹具：造一份持久化的半写租约（态='半写'），模拟进程被杀死后的残留。"""
    with _写锁:
        c.execute("BEGIN IMMEDIATE")
        try:
            残留 = c.execute("SELECT 臂号 FROM 臂租位 WHERE 臂号=?", (臂号,)).fetchone()
            if 残留 is not None:
                c.execute("DELETE FROM 臂租位 WHERE 臂号=?", (臂号,))
            契号 = f"半写-{臂号}-{器号}-{int(_now()*1000)}-{secrets.token_hex(2)}"
            ts = _now()
            c.execute(
                "INSERT INTO 臂租位(臂号,契号,器号,通道,证摘要,态,立契时,半写因由)"
                " VALUES(?,?,?,?,?,?,?,?)",
                (臂号, 契号, 器号, 通道_示教器侧, None, 态_半写, ts, 因由),
            )
            _记流水(c, "制造半写", "半写残留", 臂号=臂号, 器号=器号, 契号=契号, 文案=因由)
            c.commit()
        except Exception:
            c.rollback()
            raise
    return {"ok": True, "臂号": 臂号, "契号": 契号, "态": 态_半写, "活租约": 活租约数(c, 臂号)}


def 制造双通道并记(c: sqlite3.Connection, 臂号: str = 臂甲, 器号: str = 甲器) -> dict[str, Any]:
    """故障夹具：正常承租后再把证材补写到臂占用位侧，制造双通道并记。"""
    r = 甲器承租(c, 臂号)
    if not r["ok"]:
        return r
    with _写锁:
        c.execute(
            "UPDATE 臂租位 SET 证摘要=?, 通道=? WHERE 契号=?",
            (r["证摘要"], 通道_臂位侧, r["契号"]),
        )
        _记流水(c, "制造双通道并记", "故障", 臂号=臂号, 器号=器号, 契号=r["契号"],
                错码=错码_双通道, 文案="验收注入：同一租约两侧并记证材")
        c.commit()
    return {"ok": True, "契号": r["契号"], "双通道": True}


def 拉起恢复(c: sqlite3.Connection) -> dict[str, Any]:
    """服务拉起时的租约恢复：回滚一切半写/核不出证的租约，失败闭合。

    - ``态='半写'`` 的残留租约位直接回滚删除（它从未成为有效租约，不计徽）；
    - ``态='活'`` 但按单通道口径核不出租约证的，回滚删除（无证假绿即错）；
    - 孤儿器租契（有契无位）置废；
    恢复后每臂活租约至多一份，且都能核证。
    """
    回滚: list[dict[str, Any]] = []
    with _写锁:
        c.execute("BEGIN IMMEDIATE")
        try:
            for row in c.execute("SELECT * FROM 臂租位 WHERE 态=?", (态_半写,)).fetchall():
                c.execute("DELETE FROM 臂租位 WHERE 臂号=? AND 态=?", (row["臂号"], 态_半写))
                _upsert器态(c, row["器号"], row["臂号"], "空闲", None)
                _记流水(c, "半写回滚", "回滚", 臂号=row["臂号"], 器号=row["器号"], 契号=row["契号"],
                        文案=f"拉起恢复：半写租约 {row['契号']} 回滚，不计活租约。",
                        明细={"因由": row["半写因由"]})
                回滚.append({"臂号": row["臂号"], "契号": row["契号"], "原因": "半写"})

            for row in c.execute("SELECT * FROM 臂租位 WHERE 态=?", (态_活,)).fetchall():
                核 = _核证行(c, row)
                if not 核["ok"]:
                    c.execute("DELETE FROM 臂租位 WHERE 臂号=? AND 态=?", (row["臂号"], 态_活))
                    c.execute("UPDATE 器租契 SET 态=? WHERE 契号=?", (态_废, row["契号"]))
                    _upsert器态(c, row["器号"], row["臂号"], "空闲", None)
                    _记流水(c, "无证回滚", "回滚", 臂号=row["臂号"], 器号=row["器号"], 契号=row["契号"],
                            错码=核["错码"], 文案=核["文案"])
                    回滚.append({"臂号": row["臂号"], "契号": row["契号"], "原因": 核["错码"]})

            for q in c.execute(
                "SELECT q.契号 FROM 器租契 q LEFT JOIN 臂租位 s ON s.契号=q.契号 WHERE s.契号 IS NULL AND q.态=?",
                ("持",),
            ).fetchall():
                c.execute("UPDATE 器租契 SET 态=? WHERE 契号=?", (态_废, q["契号"]))
                _记流水(c, "孤儿契置废", "置废", 契号=q["契号"], 文案="拉起恢复：有契无臂位，孤儿租契置废。")

            c.commit()
        except Exception:
            c.rollback()
            raise

    核 = 租约核(c)
    return {"ok": True, "回滚数": len(回滚), "回滚": 回滚,
            "恢复后活租约": 活租约数(c), "核证位": 核["核证位"]}


# ---- 核对面板（教索核租约列）---------------------------------------------
def 租约核(c: sqlite3.Connection) -> dict[str, Any]:
    """教索核-租约切口：逐臂列「臂号 / 租约证有无 / 甲器态 / 乙器态」。"""
    行: list[dict[str, Any]] = []
    问题: list[dict[str, Any]] = []
    for a in c.execute("SELECT 臂号,名,可租 FROM 租臂册 ORDER BY 序,臂号").fetchall():
        臂号 = a["臂号"]
        slot = c.execute(
            "SELECT * FROM 臂租位 WHERE 臂号=? AND 态=?", (臂号, 态_活)
        ).fetchone()
        半写 = c.execute(
            "SELECT COUNT(*) FROM 臂租位 WHERE 臂号=? AND 态=?", (臂号, 态_半写)
        ).fetchone()[0]
        if slot is None:
            证有无 = "无" if 半写 == 0 else "半写"
            if 半写:
                问题.append({"臂号": 臂号, "错码": "半写残留"})
        else:
            核 = _核证行(c, slot)
            if 核["ok"]:
                证有无 = "有"
            else:
                证有无 = "无"
                问题.append({"臂号": 臂号, "错码": 核["错码"]})
        甲态 = _器态(c, 甲器, 臂号)
        乙态 = _器态(c, 乙器, 臂号)
        # 若簿上态与实际持约不一致，以租位+核证为准校正展示（但不改写历史流水）
        if slot is not None and 证有无 == "有":
            if slot["器号"] == 甲器:
                甲态 = "承租中"
                if 乙态 not in ("对撞被拒",):
                    乙态 = "空闲"
            elif slot["器号"] == 乙器:
                乙态 = "承租中"
                if 甲态 not in ("对撞被拒",):
                    甲态 = "空闲"
        else:
            # 无有效活约时，「承租中」必是陈旧态，回落空闲；「对撞被拒」作为最近拒包留痕保留
            if 甲态 == "承租中":
                甲态 = "空闲"
            if 乙态 == "承租中":
                乙态 = "空闲"
        行.append({
            "臂号": 臂号,
            "名": a["名"],
            "可租": bool(a["可租"]),
            "租约证有无": 证有无,
            "甲器态": 甲态,
            "乙器态": 乙态,
            "活租约": 1 if slot is not None else 0,
            "持约器": slot["器号"] if slot is not None else None,
            "契号": slot["契号"] if slot is not None else None,
            "证通道": (slot["通道"] if slot is not None else None),
        })
    for d in 查双通道并记(c):
        问题.append(d)
    活总数 = sum(r["活租约"] for r in 行)
    核证位 = "通过" if not 问题 else "错"
    return {
        "ok": not 问题,
        "核证位": 核证位,
        "行": 行,
        "问题": 问题,
        "活租约总数": 活总数,
        "口径": "同一臂一份有效租约；租约证单通道；无证假绿即错",
    }


def 租约徽(c: sqlite3.Connection) -> dict[str, Any]:
    """租约徽数据源：徽数完全由后端活租位给出，前端禁加减。"""
    核 = 租约核(c)
    return {
        "ok": 核["ok"],
        "核证位": 核["核证位"],
        "活租约总数": 核["活租约总数"],
        "徽": [
            {"臂号": r["臂号"], "徽数": r["活租约"], "租约证有无": r["租约证有无"],
             "持约器": r["持约器"], "徽文": f"{r['臂号']}·{r['活租约']}"}
            for r in 核["行"]
        ],
    }


# ---- 组合链步骤 ----------------------------------------------------------
def 揭证复测(c: sqlite3.Connection, 臂号: str = 臂甲, 抢器号: str = 乙器) -> dict[str, Any]:
    """揭证后再双租：先读出并核活租约证（揭证），再让另一器对撞复测。"""
    揭证 = 读租约证(c, 臂号=臂号)
    复测 = 承租(c, 臂号, 抢器号)
    return {
        "ok": True,
        "臂号": 臂号,
        "揭证": 揭证,
        "复测对撞": 复测,
        "红拒": (复测.get("ok") is False and 复测.get("错码") == 错码_互斥),
        "活租约数": 活租约数(c, 臂号),
    }


def 邻臂对照(c: sqlite3.Connection, 甲臂: str = 臂甲, 邻臂: str = 臂乙) -> dict[str, Any]:
    """邻臂对照：甲臂票禁串邻臂；邻臂可独立承租且各持各票。"""
    快照 = 租约核(c)
    对照: list[dict[str, Any]] = []
    甲票 = None
    for r in 快照["行"]:
        if r["臂号"] == 甲臂 and r["契号"] and r["租约证有无"] == "有":
            甲票 = r["契号"]
    串甲到邻 = 验票(c, 甲票, 邻臂) if 甲票 else {"ok": False, "错码": 错码_未租, "文案": f"{甲臂} 尚无有效票可对照"}
    对照.append({"动作": f"{甲臂}票用于{邻臂}", "结果": 串甲到邻})

    邻现 = 读租约证(c, 臂号=邻臂)
    if 邻现.get("ok"):
        # 邻臂已有有效租约（可能是对照链先前步骤租的）：直接读证，不再抢
        邻承租 = {"ok": True, "臂号": 邻臂, "器号": 邻现.get("器号"),
                  "契号": 邻现.get("契号"), "已存在": True}
        乙票 = 邻现.get("契号")
        邻证 = 邻现
    elif 臂可租(c, 邻臂):
        邻承租 = 甲器承租(c, 邻臂)
        if 邻承租.get("ok"):
            乙票 = 邻承租["契号"]
            邻证 = 读租约证(c, 臂号=邻臂)
        else:
            乙票 = None
            邻证 = None
    else:
        邻承租 = {"ok": False, "错码": 错码_不可租}
        乙票 = None
        邻证 = None
    if 乙票:
        串邻到甲 = 验票(c, 乙票, 甲臂)
        对照.append({"动作": f"{邻臂}票用于{甲臂}", "结果": 串邻到甲})
    跨验 = [x["结果"] for x in 对照]
    串票全部拦截 = all(
        r.get("ok") is False and r.get("错码") == 错码_串臂 for r in 跨验
    )
    return {
        "ok": True,
        "对照": 对照,
        "串票全部拦截": 串票全部拦截,
        "邻臂承租": 邻承租,
        "邻臂证": 邻证,
        "核": 租约核(c),
    }


def 导出租契流水(c: sqlite3.Connection, 路径: str | Path | None = None) -> list[dict[str, Any]]:
    """导出租契流水（按时间/流水号排序）；给路径则同时写 UTF-8 JSON。"""
    rows = c.execute("SELECT * FROM 租契流水 ORDER BY 时 ASC, 流水号 ASC").fetchall()
    行 = [dict(r) for r in rows]
    if 路径 is not None:
        p = Path(路径)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(行, ensure_ascii=False, indent=2), encoding="utf-8")
    return 行


def 重置租约态(c: sqlite3.Connection) -> dict[str, Any]:
    """清空租约运行态（臂租位/器租契/器态簿），保留租契流水审计账与租臂册。

    点验链中途切换场景时使用：流水是只追加的契账，不得随状态重置而抹掉。
    """
    for t in ("器态簿", "器租契", "臂租位"):
        c.execute(f"DELETE FROM {t}")
    c.commit()
    return {"ok": True, "已清": ["臂租位", "器租契", "器态簿"]}


def 清场租约(c: sqlite3.Connection) -> dict[str, Any]:
    """清空租约全部数据（含租契流水）；保留租臂册播种。用于整体复位。"""
    for t in ("租契流水", "器态簿", "器租契", "臂租位"):
        c.execute(f"DELETE FROM {t}")
    c.commit()
    return {"ok": True, "已清": ["臂租位", "器租契", "器态簿", "租契流水"]}
