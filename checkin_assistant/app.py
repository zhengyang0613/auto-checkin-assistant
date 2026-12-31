"""应用启动：单实例锁、主题、主窗口、托盘常驻."""

from __future__ import annotations

import sys

from PySide6.QtCore import QLockFile
from PySide6.QtWidgets import QApplication, QMessageBox

from . import APP_DISPLAY_NAME, runtime

# 注意：QtWebEngineWidgets 必须在 QApplication 创建前导入（web 模块顶层完成导入）
from . import web as _web  # noqa: F401
from .paths import ensure_dir
from .store import Settings
from .theme import apply_theme


def run(argv: list[str] | None = None) -> int:
    argv = list(sys.argv if argv is None else argv)
    app = QApplication(argv)
    app.setApplicationName("CheckinAssistant")
    app.setApplicationDisplayName(APP_DISPLAY_NAME)
    app.setQuitOnLastWindowClosed(False)  # 常驻托盘

    settings = Settings()
    ensure_dir(settings.data_dir)

    lock = QLockFile(str(settings.data_dir / "CheckinAssistant.lock"))
    lock.setStaleLockTime(30_000)
    if not lock.tryLock(100):
        QMessageBox.information(None, APP_DISPLAY_NAME, "程序已经在运行，请从系统托盘打开已有窗口。")
        return 0

    runtime.init(settings)
    apply_theme(app)

    if "--selftest-web" in argv or "--selftest-offline" in argv:
        return _selftest_web(app, settings, offline="--selftest-offline" in argv)

    from .main_window import MainWindow

    window = MainWindow(settings)
    if settings.get_bool("minimize_to_tray") and window.tray is not None:
        # 启动时最小化到托盘：隐藏主窗口，仅托盘图标可见
        window.hide()
    else:
        window.show()
    code = app.exec()
    try:
        lock.unlock()
    except Exception:
        pass
    return code


def _selftest_web(app: QApplication, settings, offline: bool = False) -> int:
    """发布包自检：结果写入 data/selftest.log，进程以 0（成功）/2（失败）/3（超时）退出。

    --selftest-web      加载 https://www.workbuddy.cn 并执行 01 号原版 JS 模板（验证完整链路，需联网）
    --selftest-offline  加载本地 data: 页面并执行一段 JS（仅验证打包后的 QtWebEngine 引擎可用，不联网）
    """
    from PySide6.QtCore import QTimer

    from .js_templates import render
    from .web import BrowserTask, BrowserTaskManager

    log_path = settings.data_dir / "selftest.log"

    def write(text: str) -> None:
        try:
            log_path.write_text(text, encoding="utf-8")
        except Exception:
            pass

    def done(ok: bool, text: str) -> None:
        write(f"ok={ok}\n{text}\n")
        QTimer.singleShot(200, lambda: app.exit(0 if ok else 2))

    if offline:
        url = "data:text/html,<html><body><h1>selftest</h1></body></html>"
        expr = (
            "async function(){ return JSON.stringify({ok:true, href: location.href, "
            "title: document.title || '', text: (document.body ? document.body.innerText : '')}); }"
        )
    else:
        url = "https://www.workbuddy.cn/profile/growth-center"
        expr = render("workbuddy_all.js", "login")
    task = BrowserTask("workbuddy", "selftest", url, expr, done, timeout_ms=45000, title="selftest")
    QTimer.singleShot(300, lambda: BrowserTaskManager.instance().submit(task))
    QTimer.singleShot(70_000, lambda: app.exit(3))
    return app.exec()
