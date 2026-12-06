# -*- coding: utf-8 -*-
"""题面点验②：test_双器同抢红.py —— 两台示教器同抢同一臂，必须红。

- 顺序对撞：乙器收到固定「租约互斥」拒包，文案逐字固定，租斥号与臂号同包；
- 真双线程（Barrier 同时发起、各开连接）多轮对撞：恰好一成一败，
  败方失败闭合，库内活租约与租约证始终各一；
- 双臂落点互斥是邻题故事，本目录不掺入其夹具，本切口只认租约证。
"""
from __future__ import annotations

import threading

固定互斥文案 = "租斥：租约互斥——同一臂同一时刻只许一份有效租约"


def test_顺序双器对撞_乙器收固定租约互斥拒包(pendant_lease_ok):
    h = pendant_lease_ok
    门, c = h["门"], h["c"]

    a = 门.甲器承租(c, "臂甲")
    assert a["ok"] is True, a

    b = 门.乙器承租(c, "臂甲")
    assert b["ok"] is False, "乙器对撞必须被拒（红）"
    # 错码租约互斥；前缀租斥；租斥号与臂号同屏/同包
    assert b["错码"] == "租约互斥"
    assert b["前缀"] == "租斥"
    assert b["租斥号"] == "租斥/租约互斥"
    assert b["臂号"] == "臂甲"
    # 双器拒包固定租约互斥文案（逐字）
    assert b["文案"] == 固定互斥文案
    assert "租斥" in b["文案"] and "租约互斥" in b["文案"]
    assert b["已有器号"] == "甲器"

    # 拒后口径不塌：活租约仍为一，证仍是甲器那份
    assert 门.活租约数(c, "臂甲") == 1
    z = 门.读租约证(c, 臂号="臂甲")
    assert z["ok"] and z["器号"] == "甲器" and z["契号"] == a["契号"]

    k = 门.租约核(c)
    row = next(r for r in k["行"] if r["臂号"] == "臂甲")
    assert row["租约证有无"] == "有"
    assert row["甲器态"] == "承租中"
    assert row["乙器态"] == "对撞被拒"
    assert k["核证位"] == "通过"

    流 = 门.导出租契流水(c)
    assert any(
        x["动作"] == "双器对撞"
        and x["结果"] == "拒:租约互斥"
        and x["租斥号"] == "租斥/租约互斥"
        and x["臂号"] == "臂甲"
        for x in 流
    )


def test_真双线程双器同抢_失败闭且活约证各一(pendant_lease_ok):
    h = pendant_lease_ok
    门 = h["门"]
    root = h["root"]
    预置 = root / "fixtures" / "预置臂.json"

    for 轮 in range(5):
        d2 = h["目录"] / f"thread-race-{轮}"
        d2.mkdir(parents=True, exist_ok=True)
        c0 = 门.开连接(d2)
        门.初始化(c0)
        门.播种臂册(c0, 预置路径=预置)
        c0.close()

        包: list[tuple[str, dict]] = []
        障碍 = threading.Barrier(2)

        def 抢(器号: str) -> None:
            cc = 门.开连接(d2)
            try:
                障碍.wait(timeout=10)  # 两线程同时发起，制造真实同抢
                r = 门.承租(cc, "臂甲", 器号)
                包.append((器号, r))
            finally:
                cc.close()

        t甲 = threading.Thread(target=抢, args=("甲器",), name=f"甲器-{轮}")
        t乙 = threading.Thread(target=抢, args=("乙器",), name=f"乙器-{轮}")
        t甲.start()
        t乙.start()
        t甲.join(20)
        t乙.join(20)
        assert not t甲.is_alive() and not t乙.is_alive(), "对撞线程超时未闭合"

        assert len(包) == 2, 包
        成 = [(q, r) for q, r in 包 if r.get("ok") is True]
        败 = [(q, r) for q, r in 包 if r.get("ok") is False]
        assert len(成) == 1, f"每轮必须恰好一成：{包}"
        assert len(败) == 1, f"每轮必须恰好一败：{包}"
        败器, 败包 = 败[0]
        assert 败包["错码"] == "租约互斥"
        assert 败包["前缀"] == "租斥"
        assert 败包["文案"] == 固定互斥文案
        assert 败包["臂号"] == "臂甲"
        成器, 成包 = 成[0]
        assert 成包["器号"] == 成器

        cc = 门.开连接(d2)
        try:
            assert 门.活租约数(cc, "臂甲") == 1
            assert cc.execute("SELECT COUNT(*) FROM 臂租位 WHERE 态='活'").fetchone()[0] == 1
            assert cc.execute("SELECT COUNT(*) FROM 器租契 WHERE 态='持'").fetchone()[0] == 1
            k = 门.租约核(cc)
            assert k["核证位"] == "通过", k
            row = next(r for r in k["行"] if r["臂号"] == "臂甲")
            assert row["租约证有无"] == "有" and row["活租约"] == 1
        finally:
            cc.close()


def test_双器同抢不得出现徽二证空的假绿(pendant_lease_ok):
    """题面事故形态：徽跳成二、租约证栏空 —— 本切口必须以核证拦截。"""
    h = pendant_lease_ok
    门, c = h["门"], h["c"]
    门.甲器承租(c, "臂甲")
    门.乙器承租(c, "臂甲")  # 被拒
    k = 门.租约核(c)
    臂甲行 = next(r for r in k["行"] if r["臂号"] == "臂甲")
    assert 臂甲行["活租约"] == 1          # 徽永不跳二
    assert 臂甲行["租约证有无"] == "有"    # 证栏不得空
    assert k["活租约总数"] == 1
    assert k["核证位"] == "通过"
