# -*- coding: utf-8 -*-
"""题面点验③：test_租约半写回滚.py —— 半写租约必须回滚，拉起后禁假双租。

- 夹具 pendant_lease_torn：持久化的崩溃半写残留（臂租位 态='半写'，无证）；
- 拉起恢复（与服务 startup 同一函数）回滚半写，半写不计活约、不进徽；
- 回滚后重新承租为绿且活约为一，再双抢仍红（半写没有变成第二份假租约）；
- 故障注入「证写前」证明承租与证写入同一事务、同成败；
- 双通道并记即错，核证不得假绿，恢复对无证活约失败闭合。
"""
from __future__ import annotations

import pytest


def test_torn夹具_半写残留存在但不计活约(pendant_lease_torn):
    h = pendant_lease_torn
    门, c = h["门"], h["c"]
    assert h["半写"]["态"] == "半写"
    assert c.execute("SELECT COUNT(*) FROM 臂租位 WHERE 态='半写'").fetchone()[0] == 1
    # 关键：半写行不是有效租约，活租约徽必须为 0
    assert 门.活租约数(c, "臂甲") == 0
    核 = 门.租约核(c)
    row = next(r for r in 核["行"] if r["臂号"] == "臂甲")
    assert row["租约证有无"] == "半写"


def test_拉起恢复_半写回滚且恢复后禁假双租(pendant_lease_torn):
    h = pendant_lease_torn
    门, c = h["门"], h["c"]

    r = 门.拉起恢复(c)
    assert r["ok"] is True, r
    assert r["回滚数"] >= 1
    assert any(x["臂号"] == "臂甲" and x["原因"] == "半写" for x in r["回滚"])
    assert c.execute("SELECT COUNT(*) FROM 臂租位 WHERE 态='半写'").fetchone()[0] == 0
    assert 门.活租约数(c, "臂甲") == 0

    核 = 门.租约核(c)
    row = next(x for x in 核["行"] if x["臂号"] == "臂甲")
    assert row["租约证有无"] == "无"
    assert row["活租约"] == 0
    assert 核["核证位"] == "通过"  # 脏残留清掉后核证面干净

    # 拉起后甲器重新承租：正例绿、活约为一
    a = 门.甲器承租(c, "臂甲")
    assert a["ok"] is True, a
    assert 门.活租约数(c, "臂甲") == 1
    assert 门.读租约证(c, 臂号="臂甲")["ok"] is True

    # 半写残留并未化身第二份活租约；乙器再抢依旧失败闭合
    b = 门.乙器承租(c, "臂甲")
    assert b["ok"] is False
    assert b["错码"] == "租约互斥"
    assert b["文案"] == 门.固定互斥文案
    assert 门.活租约数(c, "臂甲") == 1
    assert c.execute("SELECT COUNT(*) FROM 臂租位 WHERE 态='活'").fetchone()[0] == 1


def test_证写前崩溃_承租与证写入同成败(pendant_lease_ok):
    h = pendant_lease_ok
    门, c = h["门"], h["c"]

    with pytest.raises(门.租斥故障):
        门.甲器承租(c, "臂甲", 故障注入="证写前")

    # 事务回滚：租约位与租约证两侧零残留（同成败，不留半写）
    assert c.execute("SELECT COUNT(*) FROM 臂租位").fetchone()[0] == 0
    assert c.execute("SELECT COUNT(*) FROM 器租契").fetchone()[0] == 0
    assert 门.活租约数(c, "臂甲") == 0

    # 故障清除后通道恢复，单器正例仍绿
    r = 门.甲器承租(c, "臂甲")
    assert r["ok"] is True
    assert 门.活租约数(c, "臂甲") == 1
    assert 门.读租约证(c, 臂号="臂甲")["ok"] is True


def test_双通道并记即错_核证不假绿_恢复闭合(pendant_lease_ok):
    h = pendant_lease_ok
    门, c = h["门"], h["c"]

    d = 门.制造双通道并记(c, "臂甲", "甲器")
    assert d["ok"] is True and d["双通道"] is True

    # 同一租约两条通道都有证材 → 核证必须判错，禁止假绿
    z = 门.读租约证(c, 臂号="臂甲")
    assert z["ok"] is False
    assert z["错码"] == "双通道并记"
    assert z["租约证有无"] == "无"

    k = 门.租约核(c)
    assert k["核证位"] == "错"
    assert any(p["错码"] == "双通道并记" and p["臂号"] == "臂甲" for p in k["问题"])

    # 拉起恢复对核不出证的活租约失败闭合：回滚后无活约
    r = 门.拉起恢复(c)
    assert r["ok"] is True
    assert 门.活租约数(c, "臂甲") == 0
    assert 门.租约核(c)["核证位"] == "通过"
