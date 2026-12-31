"""自动签到助手 V1.2 复刻版入口.

用法：
    python main.py
依赖：
    pip install -r requirements.txt
"""

from __future__ import annotations

import os
import sys
from urllib.parse import urlsplit

# 与原程序 WebView2 的启动参数等价：禁用后台标签节流，保证隐藏页面里的定时器与 fetch 正常执行
_flags = [
    "--disable-background-timer-throttling",
    "--disable-renderer-backgrounding",
    "--disable-backgrounding-occluded-windows",
    "--no-sandbox",  # 与原程序 WebView2 启动参数一致
]

# 若系统通过环境变量配置了 HTTP 代理（部分公司网络/工具链），让 Chromium 也走同一代理；
# 未配置时沿用 Windows 系统代理设置。
_proxy = os.environ.get("HTTPS_PROXY") or os.environ.get("HTTP_PROXY") or os.environ.get("https_proxy") or os.environ.get("http_proxy")
if _proxy:
    try:
        _u = urlsplit(_proxy if "://" in _proxy else "http://" + _proxy)
        if _u.hostname and _u.port:
            _flags.append(f"--proxy-server={_u.hostname}:{_u.port}")
    except Exception:
        pass

os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", " ".join(_flags))

from checkin_assistant.app import run  # noqa: E402

if __name__ == "__main__":
    sys.exit(run())
