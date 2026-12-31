"""自动签到助手 V1.2 复刻版入口.

用法：
    python main.py
依赖：
    pip install -r requirements.txt
"""

from __future__ import annotations

import os
import sys

# 与原程序 WebView2 的启动参数等价：禁用后台标签节流，保证隐藏页面里的定时器与 fetch 正常执行
os.environ.setdefault(
    "QTWEBENGINE_CHROMIUM_FLAGS",
    "--disable-background-timer-throttling --disable-renderer-backgrounding --disable-backgrounding-occluded-windows",
)

from checkin_assistant.app import run  # noqa: E402

if __name__ == "__main__":
    sys.exit(run())
