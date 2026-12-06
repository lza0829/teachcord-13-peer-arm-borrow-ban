# -*- coding: utf-8 -*-
"""示教器租约独占门 HTTP 入口。

甲器入口与乙器入口拆成两个独立路由（/api/租约/甲器承租、/api/租约/乙器承租），
共用 ``pendant_lease_gate.承租`` 内核；双器同抢的败方返回 200 + 固定
``租约互斥`` 拒包体（与主链 ``ok:false + 错码`` 的回执约定一致），
前端按文案原样展示，不做任何本地加减。
"""
from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel

from app.db import 连接
from app.modules import pendant_lease_gate as 门

租约路由 = APIRouter(prefix="/api/租约", tags=["示教器租约独占"])


class 承租体(BaseModel):
    臂号: str = 门.臂甲
    证通道: str = 门.通道_示教器侧
    故障注入: str | None = None


class 臂号体(BaseModel):
    臂号: str = 门.臂甲


class 半写体(BaseModel):
    臂号: str = 门.臂甲
    器号: str = 门.甲器


def _跑(fn, *args, **kwargs):
    c = 连接()
    try:
        return fn(c, *args, **kwargs)
    except 门.租斥故障 as e:
        # 验收故障注入：以租斥拒包形态回执，而不是 500
        return {
            "ok": False,
            "错码": "半写故障",
            "前缀": 门.前缀_租斥,
            "租斥号": "租斥/半写故障",
            "文案": str(e),
        }
    finally:
        c.close()


@租约路由.get("/核")
def 租约核():
    """教索核-租约列：臂号、租约证有无、甲器态、乙器态。"""
    return _跑(门.租约核)


@租约路由.get("/徽")
def 租约徽():
    """租约徽数据源（徽数只许后端给）。"""
    return _跑(门.租约徽)


@租约路由.get("/流水")
def 租契流水():
    行 = _跑(门.导出租契流水)
    return {"ok": True, "行": 行}


@租约路由.get("/读证")
def 读证(臂号: str | None = None, 契号: str | None = None):
    return _跑(门.读租约证, 臂号, 契号)


@租约路由.post("/甲器承租")
def 甲器承租(body: 承租体):
    """甲器（示教器 A）独立入口。"""
    return _跑(
        门.甲器承租,
        body.臂号,
        证通道=body.证通道,
        故障注入=body.故障注入,
    )


@租约路由.post("/乙器承租")
def 乙器承租(body: 承租体):
    """乙器（示教器 B）独立入口；同臂双抢败方收固定租约互斥文案。"""
    return _跑(
        门.乙器承租,
        body.臂号,
        证通道=body.证通道,
        故障注入=body.故障注入,
    )


@租约路由.post("/揭证复测")
def 揭证复测(body: 臂号体):
    """揭证后再双租：读出核证租约证，并让乙器对撞复测。"""
    return _跑(门.揭证复测, body.臂号)


@租约路由.post("/邻臂对照")
def 邻臂对照():
    """邻臂租约票禁串对照链。"""
    return _跑(门.邻臂对照)


@租约路由.post("/拉起恢复")
def 拉起恢复():
    """半写回滚 / 无证租约失败闭合（与 startup 同一函数）。"""
    return _跑(门.拉起恢复)


@租约路由.post("/制造半写")
def 制造半写(body: 半写体):
    """验收故障注入：造崩溃半写残留（对应夹具 pendant_lease_torn）。"""
    return _跑(门.制造半写, body.臂号, body.器号)


@租约路由.post("/制造双通道")
def 制造双通道(body: 半写体):
    """验收故障注入：制造双通道并记（应被核证判错）。"""
    return _跑(门.制造双通道并记, body.臂号, body.器号)


@租约路由.post("/重置态")
def 重置态():
    """只清租约运行态，保留租契流水。"""
    return _跑(门.重置租约态)


@租约路由.post("/清场")
def 清场租约():
    """租约切口整体复位（含流水），臂册保留。"""
    return _跑(门.清场租约)
