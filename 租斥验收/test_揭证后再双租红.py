# -*- coding: utf-8 -*-
"""题面点验④：test_揭证后再双租红.py —— 揭证复测与邻臂对照。

- 先承租、再「揭证」（按题面把租约证读出来核过），随后乙器再双租：仍红；
- 无证时读证不得假绿；
- 邻臂租约票禁串：臂甲的票拿到臂乙、臂乙的票拿到臂甲，一律 ``租约票串臂``；
  邻臂可独立承租，两臂各持各票、各一活约。
"""
from __future__ import annotations


def test_揭证后再双租_依旧红且活约证为一(pendant_lease_ok):
    h = pendant_lease_ok
    门, c = h["门"], h["c"]

    a = 门.甲器承租(c, "臂甲")
    assert a["ok"] is True

    r = 门.揭证复测(c, "臂甲", "乙器")
    assert r["ok"] is True  # 揭证-复测流程本身跑完
    assert r["臂号"] == "臂甲"

    揭 = r["揭证"]
    assert 揭["ok"] is True, 揭
    assert 揭["租约证有无"] == "有"
    assert 揭["通道"] == "示教器侧"
    assert 揭["证摘要"] == a["证摘要"]
    assert 揭["契号"] == a["契号"]

    撞 = r["复测对撞"]
    assert 撞["ok"] is False
    assert 撞["错码"] == "租约互斥"
    assert 撞["文案"] == 门.固定互斥文案
    assert r["红拒"] is True
    assert r["活租约数"] == 1

    # 揭证后库内仍是一份活约、一份证；用契号直读同一份证
    assert 门.活租约数(c, "臂甲") == 1
    z2 = 门.读租约证(c, 契号=a["契号"])
    assert z2["ok"] is True and z2["契号"] == a["契号"]


def test_未承租时揭证_无证不假绿(pendant_lease_ok):
    h = pendant_lease_ok
    门, c = h["门"], h["c"]
    z = 门.读租约证(c, 臂号="臂甲")
    assert z["ok"] is False
    assert z["错码"] == "该臂无有效租约"
    assert z["租约证有无"] == "无"


def test_邻臂租约票禁串_双向串票皆拒(pendant_lease_ok):
    h = pendant_lease_ok
    门, c = h["门"], h["c"]

    甲 = 门.甲器承租(c, "臂甲")
    assert 甲["ok"] is True
    甲票 = 甲["契号"]

    # 臂甲票 → 臂乙：串臂拒绝
    cross1 = 门.验票(c, 甲票, "臂乙")
    assert cross1["ok"] is False
    assert cross1["错码"] == "租约票串臂"
    assert cross1["票臂号"] == "臂甲"
    assert cross1["目标臂号"] == "臂乙"
    assert "臂甲" in cross1["文案"] and "臂乙" in cross1["文案"]

    # 臂乙独立承租（邻臂对照的另一侧），票只认臂乙
    乙 = 门.甲器承租(c, "臂乙")
    assert 乙["ok"] is True, 乙
    assert 乙["臂号"] == "臂乙"
    assert 门.验票(c, 乙["契号"], "臂乙")["ok"] is True

    # 臂乙票 → 臂甲：同样串臂拒绝
    cross2 = 门.验票(c, 乙["契号"], "臂甲")
    assert cross2["ok"] is False
    assert cross2["错码"] == "租约票串臂"
    assert cross2["票臂号"] == "臂乙" and cross2["目标臂号"] == "臂甲"

    # 两臂各一份活约，票互不串
    assert 门.活租约数(c, "臂甲") == 1
    assert 门.活租约数(c, "臂乙") == 1
    k = 门.租约核(c)
    assert k["核证位"] == "通过"
    assert {r["臂号"]: r["租约证有无"] for r in k["行"] if r["臂号"] in ("臂甲", "臂乙")} == {
        "臂甲": "有", "臂乙": "有"
    }


def test_邻臂对照组合链_串票全拦且邻臂可独立持约(pendant_lease_ok):
    h = pendant_lease_ok
    门, c = h["门"], h["c"]
    门.甲器承租(c, "臂甲")  # 现场链起点：甲器承租臂甲

    r = 门.邻臂对照(c, "臂甲", "臂乙")
    assert r["ok"] is True
    assert r["串票全部拦截"] is True
    assert r["邻臂承租"]["ok"] is True, r["邻臂承租"]
    assert r["邻臂承租"]["臂号"] == "臂乙"
    assert r["邻臂证"]["ok"] is True and r["邻臂证"]["臂号"] == "臂乙"
    # 对照里两张跨臂验票都必须是串臂拒包
    for 项 in r["对照"]:
        果 = 项["结果"]
        assert 果["ok"] is False and 果["错码"] == "租约票串臂"
