"""站点页面基类."""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QWidget


class SitePage(QWidget):
    """所有站点页面的基类：统一 一键签到 / 定时任务 / 重试 接口。"""

    loginExpired = Signal(str)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        # 注意：site_id 由子类以类属性声明，这里不要覆盖
        self._busy = False

    # -- 供主窗口 / 调度器调用 ------------------------------------------------
    def default_command(self) -> str:
        """全局「一键签到已登录账号」/ 每日定时使用的命令键。"""
        return "sign"

    def auto_command(self) -> str:
        """开机自动签到 / 定时使用的命令键（WorkBuddy 用 all）。"""
        return self.default_command()

    def run_command(self, key: str, on_finished=None) -> None:  # pragma: no cover - 抽象
        raise NotImplementedError

    def retry_due(self) -> None:
        """失败的账号到达重试时间时由主窗口定时调用。"""

    def on_shown(self) -> None:
        """切到该页面时调用（可选自动查询状态）。"""

    def is_busy(self) -> bool:
        return self._busy
