# -*- coding: utf-8 -*-
"""题面点验①：test_单器承租绿.py —— 单器承租正例必须绿。

链位：甲器承租 → 读租约证 → 教索核四列 → 导出租契流水。
钉死口径：seed 臂甲可租；单器承租后该臂活租约须为一；
租约证能按题面核出且只走一条通道；租约徽数字来自后端。
"""
from __future__ import annotations


def test_夹具_pendant_lease_ok_seed臂甲可租(pendant_lease_ok):
    h = pendant_lease_ok
    门, c = h["门"], h["c"]
    行 = c.execute("SELECT 臂号,名,可租 FROM 租臂册 WHERE 臂号='臂甲'").fetchone()
    assert 行 is not None
    assert 行["可租"] == 1, "题面钉死 seed 臂甲可租"
    assert 门.活租约数(c, "臂甲") == 0


def test_甲器单器承租绿_活租约须为一(pendant_lease_ok):
    h = pendant_lease_ok
    门, c = h["门"], h["c"]

    r = 门.甲器承租(c, "臂甲")
    assert r["ok"] is True, r
    assert r["臂号"] == "臂甲"
    assert r["器号"] == "甲器"
    assert r["租约证有无"] == "有"
    assert r["证通道"] == "示教器侧"
    assert r["契号"].startswith("租契-臂甲-甲器-")

    # 租斥口径第一钉：单器承租后活租约须为一（徽不能跳成二）
    assert 门.活租约数(c, "臂甲") == 1
    assert 门.活租约数(c) == 1
    assert c.execute("SELECT COUNT(*) FROM 臂租位 WHERE 态='活'").fetchone()[0] == 1
    assert c.execute("SELECT COUNT(*) FROM 器租契 WHERE 态='持'").fetchone()[0] == 1

    # 租约证须能按题面核证，且与承租回执同摘要
    z = 门.读租约证(c, 臂号="臂甲")
    assert z["ok"] is True, z
    assert z["租约证有无"] == "有"
    assert z["通道"] == "示教器侧"  # 只留一条通道
    assert z["证摘要"] == r["证摘要"]
    assert z["核证"] == "通过"

    # 教索核列：臂号、租约证有无、甲器态、乙器态（四列齐备且取值正确）
    k = 门.租约核(c)
    assert k["核证位"] == "通过" and k["问题"] == []
    row = next(x for x in k["行"] if x["臂号"] == "臂甲")
    for 列 in ("臂号", "租约证有无", "甲器态", "乙器态"):
        assert 列 in row, f"教索核缺列：{列}"
    assert row["租约证有无"] == "有"
    assert row["甲器态"] == "承租中"
    assert row["乙器态"] == "空闲"
    assert row["活租约"] == 1
    assert row["持约器"] == "甲器"

    # 租约徽数据源：徽数由后端给出（前端禁加减）
    徽 = 门.租约徽(c)
    b = next(x for x in 徽["徽"] if x["臂号"] == "臂甲")
    assert b["徽数"] == 1 and b["租约证有无"] == "有"

    # 租契流水留痕，可导出
    流 = 门.导出租契流水(c)
    assert any(
        x["动作"] == "甲器承租" and x["结果"] == "成" and x["臂号"] == "臂甲"
        for x in 流
    )


def test_甲器入口与乙器入口是拆开的独立入口(pendant_lease_ok):
    h = pendant_lease_ok
    门, c = h["门"], h["c"]
    assert callable(门.甲器承租)
    assert callable(门.乙器承租)
    # 两个入口各自带器号身份；甲器占约后，乙器入口走互斥拒包而非共享计数
    assert 门.甲器承租(c, "臂甲")["ok"] is True
    r = 门.乙器承租(c, "臂甲")
    assert r["ok"] is False
    assert r["错码"] == "租约互斥"
    assert 门.活租约数(c, "臂甲") == 1
