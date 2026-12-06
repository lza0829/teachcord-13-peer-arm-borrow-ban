#!/usr/bin/env bash
# 租斥验收 · 跑四测两脚本（现场点验链的自动化入口）
#
#   四测（租斥验收目录单放）：
#     test_单器承租绿.py        甲器承租正例，单器后活租约须为一
#     test_双器同抢红.py        甲/乙双器同抢，固定租约互斥拒包 + 真双线程
#     test_租约半写回滚.py      半写回滚、同成败、双通道并记即错
#     test_揭证后再双租红.py    揭证复测仍红、邻臂租约票禁串
#
#   两脚本（仓库 scripts/）：
#     scripts/租约双器对撞.py    11 项现场检查，真双线程 5 轮对撞
#     scripts/租约证半写.py      11 项现场检查，半写/回滚/禁假双租
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
PY="${PYTHON:-}"
if [ -z "$PY" ]; then
  if [ -x "$ROOT/.venv/bin/python" ]; then PY="$ROOT/.venv/bin/python"; else PY="python3"; fi
fi
PYTEST=("$PY" -m pytest)
if ! "$PY" -m pytest --version >/dev/null 2>&1; then
  echo "pytest 不可用：$PY -m pytest 失败。可先 pip install -r "$ROOT/backend/requirements.txt"。" >&2
  exit 2
fi

echo "========== 四测：租斥验收 =========="
"${PYTEST[@]}" -v "$ROOT/租斥验收"

echo
echo "========== 两脚本：租约双器对撞 =========="
"$PY" "$ROOT/scripts/租约双器对撞.py"

echo
echo "========== 两脚本：租约证半写 =========="
"$PY" "$ROOT/scripts/租约证半写.py"

echo
echo "租斥验收四测两脚本全部点验完成。"
