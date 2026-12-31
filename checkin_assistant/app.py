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
    if "--selftest-update" in argv:
        code = _selftest_update(settings, apply="--apply" in argv)
        try:
            lock.unlock()
        except Exception:
            pass
        return code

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


def _selftest_update(settings, apply: bool = False) -> int:
    """发布包自检：--selftest-update [--apply]。

    查询更新源（可用环境变量 CHECKIN_UPDATE_FEED 指向本地假源），有新版本时下载安装包；
    带 --apply 时拉起「静默覆盖安装并重启」。结果写入 data/selftest_update.log，
    退出码 0 成功 / 2 失败。
    """
    import os

    from . import APP_VERSION
    from .updater import (
        apply_update_and_restart, download_update_asset, fetch_latest_release, is_newer,
    )

    log_path = settings.data_dir / "selftest_update.log"
    lines: list[str] = []

    def write(final: str) -> None:
        try:
            log_path.parent.mkdir(parents=True, exist_ok=True)
            log_path.write_text("\n".join(lines + [final]) + "\n", encoding="utf-8")
        except Exception as exc:  # noqa: BLE001
            print("write log failed:", exc)

    try:
        info = fetch_latest_release()
        lines.append(f"current={APP_VERSION}")
        lines.append(
            f"latest={info.get('version')} tag={info.get('tag')} "
            f"asset={info.get('asset_name')} size={info.get('asset_size')}"
        )
        if not is_newer(str(info.get("version") or ""), APP_VERSION):
            write("result=up-to-date")
            return 0
        path = download_update_asset(info)
        lines.append(f"downloaded={path} bytes={os.path.getsize(path)}")
        if apply:
            ok, msg = apply_update_and_restart(path)
            lines.append(f"apply_ok={ok} msg={msg}")
            write("result=apply-started" if ok else "result=apply-failed")
            return 0 if ok else 2
        write("result=downloaded")
        return 0
    except Exception as exc:  # noqa: BLE001
        lines.append(f"error={exc}")
        write("result=failed")
        return 2
