#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""scripts/租约证半写.py —— 租约证半写 / 回滚 / 拉起恢复点验。

点验链：故障注入「证写前」验证承租与证同成败 → 制造持久半写残留
（pendant_lease_torn 同构夹具）→ 拉起恢复回滚 → 半写后禁假双租
（重新承租为一、再抢仍红）→ 双通道并记即错 → 导出租契流水。

用法：
    python3 scripts/租约证半写.py
退出码 0 表示全部口径成立；非 0 表示有不变量被破坏。
"""
from __future__ import annotations

import sys
import tempfile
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


def main() -> int:
    print("=" * 72)
    print("租约证半写 · 同成败 / 回滚 / 拉起禁假双租 / 单通道口径")
    print("=" * 72)

    数据目录 = Path(tempfile.mkdtemp(prefix="teachcord-租约证半写-"))
    c = 门.开连接(数据目录)
    门.初始化(c)
    门.播种臂册(c, 预置路径=ROOT / "fixtures" / "预置臂.json")

    # ① 故障注入：证写入前崩溃 —— 承租与证写入必须同成败
    print("\n① 故障注入：甲器承租，在租约证写入前制造崩溃 …")
    故障接住 = False
    try:
        门.甲器承租(c, "臂甲", 故障注入="证写前")
    except 门.租斥故障 as e:
        故障接住 = True
        print(f"   接住故障并已回滚：{e}")
    租位残留 = c.execute("SELECT COUNT(*) FROM 臂租位").fetchone()[0]
    契残留 = c.execute("SELECT COUNT(*) FROM 器租契").fetchone()[0]
    print(f"   回滚后残留：臂租位={租位残留} 器租契={契残留} 活约={门.活租约数(c, '臂甲')}")
    检查("证写前故障被接住", 故障接住)
    检查("承租与证写入同成败（两侧零残留）", 租位残留 == 0 and 契残留 == 0)

    # 故障后通道恢复，单器正例绿
    r = 门.甲器承租(c, "臂甲")
    检查("故障后单器承租恢复为绿", r.get("ok") is True and 门.活租约数(c, "臂甲") == 1)
    门.重置租约态(c)  # 清掉这份健康约的运行态（保留流水），进入半写残留场景
    print("   （已重置租约运行态，租契流水保留）")

    # ② 制造持久半写（与 pytest 夹具 pendant_lease_torn 同构）
    print("\n② 制造半写租约残留（租约位已落、证未写，进程被杀死）…")
    残 = 门.制造半写(c, "臂甲", "甲器", 因由="脚本点验：模拟写证途中崩溃")
    print(f"   残留契号={残['契号']} 态={残['态']}；半写行不计活约，活约数={门.活租约数(c, '臂甲')}")
    半写数 = c.execute("SELECT COUNT(*) FROM 臂租位 WHERE 态='半写'").fetchone()[0]
    核脏 = 门.租约核(c)
    脏行 = next(x for x in 核脏["行"] if x["臂号"] == "臂甲")
    检查("半写残留就位且不计活约",
         残["态"] == "半写" and 半写数 == 1 and 门.活租约数(c, "臂甲") == 0
         and 脏行["租约证有无"] == "半写")

    # ③ 拉起恢复（与 backend startup 的 seed.初始化库 调用同一函数）
    print("\n③ 服务拉起，执行租约恢复 …")
    恢 = 门.拉起恢复(c)
    print(f"   回滚数={恢['回滚数']}；明细={恢['回滚']}；恢复后活租约={恢['恢复后活租约']}；核证位={恢['核证位']}")
    半写余 = c.execute("SELECT COUNT(*) FROM 臂租位 WHERE 态='半写'").fetchone()[0]
    检查("半写租约拉起后回滚", 恢["回滚数"] >= 1 and 半写余 == 0 and 恢["恢复后活租约"] == 0)
    检查("回滚后核证面干净", 门.租约核(c)["核证位"] == "通过")

    # ④ 禁假双租：恢复后重新承租为一，乙器再抢必须红
    print("\n④ 半写恢复后复测：甲器重新承租 → 乙器对撞 …")
    a = 门.甲器承租(c, "臂甲")
    b = 门.乙器承租(c, "臂甲")
    print(f"   甲承租 ok={a.get('ok')} 契号={a.get('契号')}")
    print(f"   乙对撞 ok={b.get('ok')} 错码={b.get('错码')} 文案={b.get('文案')}")
    证 = 门.读租约证(c, 臂号="臂甲")
    检查("恢复后单器承租绿且活约为一",
         a.get("ok") is True and 门.活租约数(c, "臂甲") == 1 and 证.get("ok") is True)
    检查("半写后禁假双租（乙器仍收固定互斥拒包）",
         b.get("ok") is False and b.get("错码") == "租约互斥"
         and b.get("文案") == 门.固定互斥文案 and 门.活租约数(c, "臂甲") == 1)

    # ⑤ 双通道并记即错（口径负例）
    print("\n⑤ 口径负例：制造同一租约双通道并记证材 …")
    门.重置租约态(c)  # 只清运行态，流水继续累积
    门.制造双通道并记(c, "臂甲", "甲器")
    z = 门.读租约证(c, 臂号="臂甲")
    k = 门.租约核(c)
    print(f"   读证 ok={z.get('ok')} 错码={z.get('错码')}；核证位={k['核证位']} 问题={k['问题']}")
    检查("双通道并记即错、核证不假绿",
         z.get("ok") is False and z.get("错码") == "双通道并记" and k["核证位"] == "错")
    恢2 = 门.拉起恢复(c)
    检查("双通道脏约经拉起恢复失败闭合", 恢2["ok"] is True and 门.活租约数(c, "臂甲") == 0)

    # ⑥ 导出租契流水
    print("\n⑥ 导出租契流水 …")
    导出路径 = 导出目录 / "租约证半写-流水.json"
    流水 = 门.导出租契流水(c, 导出路径)
    动作集 = {x["动作"] for x in 流水}
    print(f"   路径={导出路径}；{len(流水)} 条；动作含 {sorted(动作集)}")
    检查("流水已导出且覆盖半写/回滚/故障动作",
         导出路径.exists() and len(流水) >= 4
         and {"制造半写", "半写回滚"}.issubset(动作集))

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
