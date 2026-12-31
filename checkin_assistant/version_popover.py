"""侧栏版本号的浮层，集中显示检查、下载与安装状态。"""

from __future__ import annotations

from pathlib import Path
from typing import Callable

from PySide6.QtCore import QPoint, QSignalBlocker, QSize, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices, QKeyEvent, QMouseEvent
from PySide6.QtWidgets import (
    QCheckBox, QFrame, QHBoxLayout, QListWidget, QListWidgetItem, QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

from .store import Settings
from .updater import RELEASES_URL, UpdateManager, apply_update_and_restart, is_frozen
from .widgets import hline, make_button, make_label, repolish


class VersionPopover(QFrame):
    restart_requested = Signal()

    def __init__(
        self, manager: UpdateManager, settings: Settings, anchor: QPushButton, parent: QWidget,
        *, task_running: Callable[[], bool],
    ):
        super().__init__(parent, Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint)
        self.manager = manager
        self.settings = settings
        self.anchor = anchor
        self.pending_install = False
        self.pending_rollback = ""
        self.installing = False
        self.task_running = task_running
        self.rollback_message = ""
        self.shown_history: list[dict] | None = None

        self.setObjectName("versionPopover")
        self.setWindowTitle("版本与更新")
        self.setFixedWidth(304)
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 10, 14, 10)
        layout.setSpacing(7)

        heading = QHBoxLayout()
        heading.addWidget(make_label("当前版本", "versionHeading", wrap=False))
        heading.addStretch()
        self.check_button = make_button("检查更新")
        self.check_button.setObjectName("versionLink")
        self.check_button.clicked.connect(manager.check)
        heading.addWidget(self.check_button)
        layout.addLayout(heading)
        layout.addWidget(hline())

        version_row = QHBoxLayout()
        version_row.setSpacing(8)
        version_row.addWidget(make_label(f"v{manager.current_version()}", "versionNumber", wrap=False))
        self.badge = make_label("", "versionStatus", wrap=False)
        version_row.addWidget(self.badge)
        version_row.addStretch()
        layout.addLayout(version_row)

        self.detail = make_label("", "versionDetail")
        self.detail.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.detail)
        self.progress = QProgressBar()
        self.progress.setObjectName("versionProgress")
        self.progress.setAccessibleName("安装包下载进度")
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)

        actions = QHBoxLayout()
        self.release_button = make_button("查看发布")
        self.release_button.setObjectName("versionLink")
        self.release_button.clicked.connect(self._open_release)
        actions.addWidget(self.release_button)
        actions.addStretch()
        self.update_button = make_button("立即更新", primary=True)
        self.update_button.clicked.connect(self._start_update)
        actions.addWidget(self.update_button)
        self.cancel_button = make_button("取消下载")
        self.cancel_button.setObjectName("versionLink")
        self.cancel_button.clicked.connect(self._cancel_download)
        actions.addWidget(self.cancel_button)
        layout.addLayout(actions)
        layout.addWidget(hline())

        self.autocheck = QCheckBox("启动时检查更新")
        self.autocheck.setObjectName("versionAutocheck")
        self.autocheck.toggled.connect(self._set_autocheck)
        layout.addWidget(self.autocheck)

        layout.addWidget(hline())
        self.rollback_toggle = make_button("版本回退  ▸")
        self.rollback_toggle.setObjectName("versionDisclosure")
        self.rollback_toggle.setCheckable(True)
        self.rollback_toggle.setAccessibleName("版本回退")
        self.rollback_toggle.toggled.connect(self._toggle_rollback)
        layout.addWidget(self.rollback_toggle)

        self.rollback_panel = QWidget()
        rollback_layout = QVBoxLayout(self.rollback_panel)
        rollback_layout.setContentsMargins(0, 0, 0, 0)
        rollback_layout.setSpacing(6)
        self.rollback_list = QListWidget()
        self.rollback_list.setObjectName("rollbackVersions")
        self.rollback_list.setAccessibleName("选择历史版本")
        self.rollback_list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.rollback_list.currentRowChanged.connect(self._rollback_selection_changed)
        rollback_layout.addWidget(self.rollback_list)
        self.rollback_detail = make_label("", "versionDetail")
        self.rollback_detail.setTextFormat(Qt.TextFormat.PlainText)
        rollback_layout.addWidget(self.rollback_detail)

        rollback_actions = QHBoxLayout()
        rollback_actions.addStretch()
        self.rollback_retry = make_button("重试")
        self.rollback_retry.setObjectName("versionLink")
        self.rollback_retry.clicked.connect(manager.load_history)
        rollback_actions.addWidget(self.rollback_retry)
        self.rollback_button = make_button("回退并重启", primary=True)
        self.rollback_button.setObjectName("rollbackAction")
        self.rollback_button.clicked.connect(self._start_rollback)
        rollback_actions.addWidget(self.rollback_button)
        rollback_layout.addLayout(rollback_actions)
        self.rollback_panel.hide()
        layout.addWidget(self.rollback_panel)

        manager.state_changed.connect(self.refresh)
        manager.download_finished.connect(self._download_finished)
        self.refresh()

    def open(self) -> None:
        if self.isVisible():
            self.hide()
            return
        self.rollback_toggle.setChecked(False)
        with QSignalBlocker(self.autocheck):
            self.autocheck.setChecked(self.settings.get_bool("check_update_on_start"))
        if not self.manager.checked and not self.installing:
            self.manager.check()
        self.refresh()
        self._place_at_anchor()
        self.show()
        self.setFocus(Qt.FocusReason.PopupFocusReason)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            self.hide()
            event.accept()
            return
        super().keyPressEvent(event)

    def mousePressEvent(self, event: QMouseEvent) -> None:
        anchor_position = self.anchor.mapFromGlobal(event.globalPosition().toPoint())
        if self.anchor.rect().contains(anchor_position):
            self.setAttribute(Qt.WidgetAttribute.WA_NoMouseReplay)
        super().mousePressEvent(event)

    def _place_at_anchor(self) -> None:
        self.adjustSize()
        area = self.anchor.screen().availableGeometry()
        top = self.anchor.mapToGlobal(QPoint(0, 0))
        x = max(area.left(), min(top.x(), area.right() + 1 - self.width()))
        y = top.y() + self.anchor.height() + 6
        if y + self.height() > area.bottom() + 1:
            y = max(area.top(), top.y() - self.height() - 6)
        if self.pos() != QPoint(x, y):
            self.move(x, y)

    def _set_autocheck(self, enabled: bool) -> None:
        self.settings.set("check_update_on_start", enabled)

    def _open_release(self) -> None:
        url = str((self.manager.info or {}).get("html_url") or RELEASES_URL)
        QDesktopServices.openUrl(QUrl(url))

    def _toggle_rollback(self, expanded: bool) -> None:
        self.rollback_toggle.setText("版本回退  ▾" if expanded else "版本回退  ▸")
        self.rollback_panel.setVisible(expanded)
        if expanded and self.manager.history is None and not self.manager.history_error:
            self.manager.load_history()
        self.refresh()

    def _rollback_selection_changed(self) -> None:
        self.rollback_message = ""
        self.manager.rollback_error = ""
        self._refresh_rollback(self._busy())

    def _selected_rollback(self) -> str:
        entry = self.rollback_list.currentItem()
        return entry.data(Qt.ItemDataRole.UserRole) if entry is not None else ""

    def _busy(self) -> bool:
        return self.installing or self.pending_install or self.manager.checking or self.manager.downloading

    def _refresh_rollback(self, busy: bool) -> None:
        if not self.rollback_toggle.isChecked():
            return
        manager = self.manager
        history = manager.history
        if self.shown_history is not history:
            self.shown_history = history
            with QSignalBlocker(self.rollback_list):
                self.rollback_list.clear()
                for release in history or ():
                    date = release["published_at"][:10]
                    label = f"v{release['version']}   ·   {date}" if date else f"v{release['version']}"
                    item = QListWidgetItem(label)
                    item.setData(Qt.ItemDataRole.UserRole, release["version"])
                    item.setSizeHint(QSize(0, 28))
                    self.rollback_list.addItem(item)
                self.rollback_list.setCurrentRow(-1)

        self.rollback_list.setVisible(bool(history))
        if history:
            self.rollback_list.setFixedHeight(28 * min(len(history), 3) + 4)
        self.rollback_list.setEnabled(not busy)
        self.rollback_button.setVisible(bool(history))
        self.rollback_button.setEnabled(bool(self._selected_rollback()) and not busy and is_frozen())
        self.rollback_retry.setVisible(bool(manager.history_error))
        self.rollback_retry.setEnabled(not busy)
        if manager.loading_history:
            detail = "正在读取历史版本…"
        elif manager.history_error:
            detail = manager.history_error
        elif not history:
            detail = "暂无支持现有任务的历史安装包"
        elif self.rollback_message or manager.rollback_error:
            detail = self.rollback_message or manager.rollback_error
        elif not is_frozen():
            detail = "请在 Windows 安装版中执行回退"
        else:
            detail = "保留账号和任务，回退完成后自动重启"
        self.rollback_detail.setText(detail)

    def _start_update(self) -> None:
        manager = self.manager
        if self._busy() or not manager.available():
            return
        if not is_frozen():
            self._open_release()
        elif manager.installer and Path(manager.installer).is_file():
            self._install(manager.installer)
        elif (manager.info or {}).get("asset_url"):
            self.pending_install = True
            if not manager.start_download():
                self.pending_install = False
                self.refresh()

    def _start_rollback(self) -> None:
        version = self._selected_rollback()
        if self._busy() or not is_frozen() or not self.manager.rollback_release(version):
            return
        if self.task_running():
            self.rollback_message = "签到任务正在运行，请在任务完成后回退"
            self.refresh()
            return
        self.rollback_message = ""
        manager = self.manager
        if manager.rollback_version == version and manager.rollback_installer and Path(manager.rollback_installer).is_file():
            self._install(manager.rollback_installer, version)
            return

        self.pending_install = True
        self.pending_rollback = version
        if not manager.start_rollback(version):
            self.pending_install = False
            self.pending_rollback = ""
            self.refresh()

    def _cancel_download(self) -> None:
        self.pending_install = False
        self.manager.cancel_download()

    def _download_finished(self, ok: bool, payload: str) -> None:
        install = self.pending_install and ok and Path(payload).is_file()
        version = self.pending_rollback
        self.pending_install = False
        self.pending_rollback = ""
        if install:
            self._install(payload, version)
        else:
            self.refresh()

    def _install(self, installer: str, rollback_version: str = "") -> None:
        if rollback_version and self.task_running():
            self.rollback_message = "安装包已下载，请在签到任务完成后再次点击回退"
            self.refresh()
            return
        rollback = self.manager.rollback_release(rollback_version)
        if rollback_version and not rollback:
            self.rollback_message = "历史版本信息已失效，请重新检查"
            self.refresh()
            return

        ok, message = apply_update_and_restart(installer, rollback=rollback)
        if ok:
            self.installing = True
            QTimer.singleShot(0 if rollback else 900, self.restart_requested.emit)
        elif rollback:
            self.manager.rollback_installer = ""
            self.rollback_message = message
        else:
            self.manager.error = message
        self.refresh()

    def refresh(self) -> None:
        manager = self.manager
        busy = self._busy()
        self.check_button.setEnabled(not busy)
        self.update_button.setEnabled(not busy)
        self.autocheck.setEnabled(not self.installing)
        self.cancel_button.setVisible(manager.downloading)
        self.progress.setVisible(manager.downloading)

        action = ""
        detail = ""
        kind = "neutral"
        if self.installing:
            state = "正在安装"
            kind = "active"
            detail = "程序即将重启"
        elif manager.downloading:
            state = f"正在下载 v{self.pending_rollback}" if self.pending_rollback else "下载中"
            kind = "active"
            if manager.total_bytes:
                percent = min(100, int(manager.done_bytes * 100 / manager.total_bytes))
                self.progress.setRange(0, 100)
                self.progress.setValue(percent)
                detail = f"{percent}% · {manager.done_bytes / 1048576:.1f} / {manager.total_bytes / 1048576:.1f} MB"
            else:
                self.progress.setRange(0, 0)
                detail = f"已下载 {manager.done_bytes / 1048576:.1f} MB"
        elif manager.checking:
            state = "检查中"
            kind = "active"
        elif manager.available() and manager.info:
            state = "有新版本"
            kind = "new"
            detail = f"可更新至 v{manager.latest_version()}"
            if manager.info.get("asset_size"):
                detail += f" · {manager.info['asset_size'] / 1048576:.1f} MB"
            if is_frozen() and manager.installer and Path(manager.installer).is_file():
                action = "安装并重启"
            elif is_frozen() and manager.info.get("asset_url"):
                action = "立即更新"
            if manager.error:
                detail += "\n" + manager.error
        elif manager.error:
            state = "检查失败"
            kind = "error"
            detail = manager.error
        elif manager.checked and manager.info:
            state = "已是最新"
            kind = "ok"
        else:
            state = "尚未检查"

        self.badge.setText(state)
        if self.badge.property("kind") != kind:
            self.badge.setProperty("kind", kind)
            repolish(self.badge)
        self.detail.setText(detail)
        self.detail.setVisible(bool(detail))
        self.update_button.setText(action)
        self.update_button.setVisible(bool(action))
        self._refresh_rollback(busy)
        if self.isVisible():
            self._place_at_anchor()
