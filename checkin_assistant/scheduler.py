"""每日定时调度 + 失败重试巡检."""

from __future__ import annotations

from datetime import datetime
from typing import Callable, Iterable

from PySide6.QtCore import QObject, QTimer

from . import runtime
from .store import Settings


class Scheduler(QObject):
    """每 20 秒检查一次：到点触发各站点每日定时；每分钟询问各页面是否有到期重试账号。"""

    def __init__(self, settings: Settings, pages_provider: Callable[[], Iterable], parent: QObject | None = None):
        super().__init__(parent)
        self._settings = settings
        self._pages_provider = pages_provider
        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(20_000)
        self._tick_timer.timeout.connect(self._tick)

    def start(self) -> None:
        self._tick_timer.start()

    def stop(self) -> None:
        self._tick_timer.stop()

    @staticmethod
    def _has_logged_in(site: str) -> bool:
        accounts = runtime.accounts().accounts(site)
        return any(a.get("logged_in") and not a.get("auth_expired") for a in accounts)

    def _tick(self) -> None:
        now = datetime.now()
        date_text = now.strftime("%Y-%m-%d")
        hm = now.strftime("%H:%M")
        for page in list(self._pages_provider()):
            site = getattr(page, "site_id", "")
            if not site:
                continue
            # 1) 每日定时
            try:
                enabled, when = self._settings.schedule(site)
                if enabled and when == hm and self._settings.last_run(site) != date_text and self._has_logged_in(site):
                    if page.is_busy():
                        continue
                    self._settings.set_last_run(site, date_text)
                    page.run_command(page.auto_command())
            except Exception:
                pass
            # 2) 失败重试
            try:
                page.retry_due()
            except Exception:
                pass
