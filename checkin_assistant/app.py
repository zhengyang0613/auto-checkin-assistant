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
