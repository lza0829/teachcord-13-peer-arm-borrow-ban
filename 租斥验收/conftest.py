# -*- coding: utf-8 -*-
"""租斥验收目录 —— 示教器租约独占切口的共享夹具。

题面点名夹具：
- ``pendant_lease_ok`` ：seed 臂甲可租、门已初始化的健康环境（单器正例底座）；
- ``pendant_lease_torn``：带一份崩溃半写租约（态='半写'）的残损环境，
  用于「半写回滚 / 拉起后禁假双租」。

四个 ``test_*.py`` 只依赖本目录，不掺入双臂落点互斥等邻题夹具。
"""
from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]          # /workspace
BACKEND = ROOT / "backend"
sys.path.insert(0, str(BACKEND))

# 旁路（app.db 等）若被导入，数据目录也落到临时区，绝不污染仓库数据。
os.environ.setdefault(
    "数据目录", str(Path(tempfile.gettempdir()) / "teachcord-zuchi-conftest")
)

from app.modules import pendant_lease_gate as 门  # noqa: E402


@pytest.fixture
def 租库(tmp_path: Path):
    """每个测试一个独立 SQLite 库（tmp_path/租斥数据/教索.db）。"""
    d = tmp_path / "租斥数据"
    d.mkdir(parents=True, exist_ok=True)
    c = 门.开连接(d)
    门.初始化(c)
    门.播种臂册(c, 预置路径=ROOT / "fixtures" / "预置臂.json")
    yield c, d
    c.close()


@pytest.fixture
def pendant_lease_ok(租库):
    """健康夹具：臂甲 seed 可租，无任何活租约。"""
    c, d = 租库
    assert 门.臂可租(c, 门.臂甲) is True
    assert 门.活租约数(c, 门.臂甲) == 0
    return {
        "门": 门,
        "c": c,
        "目录": d,
        "root": ROOT,
        "臂甲": 门.臂甲,
        "臂乙": 门.臂乙,
        "甲器": 门.甲器,
        "乙器": 门.乙器,
    }


@pytest.fixture
def pendant_lease_torn(租库):
    """半写夹具：臂甲上有一份持久化的半写租约残留（模拟写证途中崩溃）。"""
    c, d = 租库
    残 = 门.制造半写(
        c,
        门.臂甲,
        门.甲器,
        因由="pendant_lease_torn 夹具：模拟租约位已写、租约证未写的进程崩溃残留",
    )
    assert 残["ok"] is True and 残["态"] == 门.态_半写
    assert 门.活租约数(c, 门.臂甲) == 0  # 半写绝不能被计成活约
    return {
        "门": 门,
        "c": c,
        "目录": d,
        "root": ROOT,
        "半写": 残,
        "臂甲": 门.臂甲,
        "臂乙": 门.臂乙,
        "甲器": 门.甲器,
        "乙器": 门.乙器,
    }
