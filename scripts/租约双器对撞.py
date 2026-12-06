#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scripts/租约双器对撞.py —— 租斥现场点验：双器同抢同一臂。

点验链：甲器承租 → 乙器对撞（固定租约互斥拒包）→ 读租约证 → 邻臂对照
→ 揭证复测 → 真双线程屏障对撞（失败闭）→ 教索核四列同屏 → 导出租契流水。

用法：
    python3 scripts/租约双器对撞.py
退出码 0 表示全部口径成立；非 0 表示有不变量被破坏。
本脚本只依赖标准库与 backend/app/modules/pendant_lease_gate.py。
"""
from __future__ import annotations

import sys
import tempfile
import threading
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.modules import pendant_lease_gate as 门  # noqa: E402

导出目录 = ROOT / "租斥验收" / "导出"
检查结果: list[tuple[str, bool, str]] = []


def 检查(名: str, 成立: bool, 明细: str = "") -> bool:
    检查结果.append((名, bool(成立), 明细))
    print(f"[{'PASS' if 成立 else 'FAIL'}] {名}" + (f" —— {明细}" if 明细 else ""))
    return bool(成立)


def 打印核表(c) -> None:
    k = 门.租约核(c)
    print("  教索核（租约切口）：")
    print("  ┌────────┬──────────┬──────────┬──────────┬────────┐")
    print("  │ 臂号   │ 租约证有无│ 甲器态   │ 乙器态   │ 活约数 │")
    for r in k["行"]:
        print(
            f"  │ {r['臂号']:<6} │ {r['租约证有无']:<8} │ {r['甲器态']:<8} │ "
            f"{r['乙器态']:<8} │ {r['活租约']:<6} │"
        )
    print("  └────────┴──────────┴──────────┴──────────┴────────┘")
    print(f"  核证位={k['核证位']}  活租约总数={k['活租约总数']}  问题={k['问题']}")


def main() -> int:
    print("=" * 72)
    print("租约双器对撞 · 示教器租约独占门 pendant_lease_gate")
    print("口径：同一臂一份有效租约；租约证单通道；无证假绿即错；租斥前缀=租斥")
    print("=" * 72)

    数据目录 = Path(tempfile.mkdtemp(prefix="teachcord-双器对撞-"))
    c = 门.开连接(数据目录)
    门.初始化(c)
    门.播种臂册(c, 预置路径=ROOT / "fixtures" / "预置臂.json")

    # ① 甲器承租（seed 臂甲可租）
    print("\n① 甲器入口承租 臂甲 …")
    a = 门.甲器承租(c, "臂甲")
    print(f"   回执：ok={a.get('ok')} 契号={a.get('契号')} 通道={a.get('证通道')}")
    检查("甲器单器承租绿", a.get("ok") is True, str(a.get("文案")))
    检查("单器后活租约须为一", 门.活租约数(c, "臂甲") == 1)

    # ② 乙器对撞（顺序）——固定租约互斥文案拒包
    print("\n② 乙器入口对撞 臂甲 …")
    b = 门.乙器承租(c, "臂甲")
    print(f"   拒包：{b.get('租斥号')} | 臂号={b.get('臂号')} 器号={b.get('器号')}")
    print(f"   文案：{b.get('文案')}")
    检查(
        "双器拒包固定租约互斥文案",
        b.get("ok") is False
        and b.get("错码") == "租约互斥"
        and b.get("前缀") == "租斥"
        and b.get("租斥号") == "租斥/租约互斥"
        and b.get("文案") == 门.固定互斥文案
        and b.get("臂号") == "臂甲",
        "租斥号与臂号同包",
    )
    检查("对撞后活租约仍为一", 门.活租约数(c, "臂甲") == 1)

    # ③ 读租约证（按题面核证）
    print("\n③ 读租约证 …")
    z = 门.读租约证(c, 臂号="臂甲")
    print(f"   证：ok={z.get('ok')} 有无={z.get('租约证有无')} 通道={z.get('通道')} "
          f"摘要={z.get('证摘要')} 核证={z.get('核证')}")
    检查("租约证可按题面核出且单通道",
         z.get("ok") is True and z.get("租约证有无") == "有"
         and z.get("通道") == "示教器侧" and z.get("证摘要") == a.get("证摘要"))

    # ④ 邻臂对照（票禁串）
    print("\n④ 邻臂对照（臂甲票 ↔ 臂乙）…")
    邻 = 门.邻臂对照(c, "臂甲", "臂乙")
    for 项 in 邻["对照"]:
        r = 项["结果"]
        print(f"   {项['动作']} → ok={r.get('ok')} 错码={r.get('错码')} | {r.get('文案')}")
    检查("邻臂租约票禁串（双向串票皆拒）", 邻["串票全部拦截"] is True)
    检查("邻臂臂乙可独立承租且持证",
         邻["邻臂承租"].get("ok") is True and 邻["邻臂证"].get("ok") is True)
    检查("两臂各一活约互不串",
         门.活租约数(c, "臂甲") == 1 and 门.活租约数(c, "臂乙") == 1)

    # ⑤ 揭证复测（揭证后再双租红）
    print("\n⑤ 揭证复测：揭出臂甲租约证后，乙器再双租 …")
    揭 = 门.揭证复测(c, "臂甲", "乙器")
    print(f"   揭证 ok={揭['揭证'].get('ok')}；复测对撞 ok={揭['复测对撞'].get('ok')} "
          f"错码={揭['复测对撞'].get('错码')}；红拒={揭['红拒']}；活约数={揭['活租约数']}")
    检查("揭证后再双租仍红", 揭["红拒"] is True and 揭["活租约数"] == 1)

    # ⑥ 真双线程双器对撞（Barrier 同时发起，各自连接）
    print("\n⑥ 真双线程双器对撞（5 轮，Barrier 同发）…")
    线程轮全过 = True
    for 轮 in range(5):
        d2 = 数据目录 / f"threads-{轮}"
        d2.mkdir(parents=True, exist_ok=True)
        c0 = 门.开连接(d2)
        门.初始化(c0)
        门.播种臂册(c0, 预置路径=ROOT / "fixtures" / "预置臂.json")
        c0.close()

        包: list[tuple[str, dict]] = []
        障碍 = threading.Barrier(2)

        def 抢(器号: str) -> None:
            cc = 门.开连接(d2)
            try:
                障碍.wait(timeout=10)
                包.append((器号, 门.承租(cc, "臂甲", 器号)))
            finally:
                cc.close()

        t甲 = threading.Thread(target=抢, args=("甲器",))
        t乙 = threading.Thread(target=抢, args=("乙器",))
        t甲.start(); t乙.start(); t甲.join(20); t乙.join(20)
        if t甲.is_alive() or t乙.is_alive() or len(包) != 2:
            线程轮全过 = False
            print(f"   轮{轮}: 线程未闭合/包数异常 {包}")
            continue
        成 = [r for _, r in 包 if r.get("ok")]
        败 = [r for _, r in 包 if not r.get("ok")]
        cc = 门.开连接(d2)
        try:
            活 = 门.活租约数(cc, "臂甲")
            契 = cc.execute("SELECT COUNT(*) FROM 器租契 WHERE 态='持'").fetchone()[0]
            核过 = 门.租约核(cc)["核证位"] == "通过"
        finally:
            cc.close()
        轮过 = (len(成) == 1 and len(败) == 1
                and 败[0].get("错码") == "租约互斥"
                and 败[0].get("文案") == 门.固定互斥文案
                and 活 == 1 and 契 == 1 and 核过)
        线程轮全过 = 线程轮全过 and 轮过
        print(f"   轮{轮}: 胜者={成[0].get('器号') if 成 else None} "
              f"败者={败[0].get('器号') if 败 else None} 活约={活} 证={契} 核证通过={核过} → {'OK' if 轮过 else 'BAD'}")
    检查("真双线程双器对撞须失败闭（每轮一成一败、拒包固定、活约证各一）", 线程轮全过)

    # ⑦ 教索核同屏 + 导出租契流水
    print("\n⑦ 教索核租约列同屏（租斥号与臂号同包已在②验证）：")
    打印核表(c)
    导出路径 = 导出目录 / "租约双器对撞-流水.json"
    流水 = 门.导出租契流水(c, 导出路径)
    print(f"\n⑧ 导出租契流水：{导出路径}（{len(流水)} 条）")
    检查("租契流水已导出且含对撞拒包",
         导出路径.exists() and len(流水) >= 3
         and any(x["动作"] == "双器对撞" and x["租斥号"] == "租斥/租约互斥" for x in 流水))

    c.close()

    print("\n" + "=" * 72)
    过 = sum(1 for _, ok, _ in 检查结果 if ok)
    print(f"点验结论：{过}/{len(检查结果)} 项成立")
    for 名, ok, 明细 in 检查结果:
        if not ok:
            print(f"  未过：{名} {明细}")
    print("=" * 72)
    return 0 if all(ok for _, ok, _ in 检查结果) else 1


if __name__ == "__main__":
    raise SystemExit(main())
