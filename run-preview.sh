#!/usr/bin/env bash
set -euo pipefail
cd -- "$(dirname -- "${BASH_SOURCE[0]}")"
if [[ -z "${DISPLAY:-}" ]]; then
  echo 'No X11 DISPLAY found. Run this script in an X11 desktop terminal.' >&2
  exit 2
fi
if [[ ! -x .venv/bin/python ]]; then
  echo 'Create .venv and install requirements.txt first; see README.' >&2
  exit 1
fi
source .venv/bin/activate
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"
echo '下雪桌面 · 点击托盘雪花打开面板；装饰模式按 Esc 退出；托盘菜单可退出程序。'
exec python -m snowdesktop "$@"
