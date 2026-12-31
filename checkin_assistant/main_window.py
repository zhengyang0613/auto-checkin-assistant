"""主窗口（MainWindow 复刻）：侧边导航 + 页面栈 + 系统托盘 + 一键签到 + 定时."""

from __future__ import annotations

import re

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow,
    QMenu, QPushButton, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget,
)

from . import APP_DISPLAY_NAME, APP_VERSION, runtime
from .pages import GuidePage, SettingsTab
from .plugins.base import SitePage
from .plugins.doubao import DoubaoPage
from .plugins.nav2345 import Nav2345Page
from .plugins.pojie52 import Pojie52Page
from .plugins.tieba import BaiduTiebaPage
from .plugins.traecn import TraeCnPage
from .plugins.travel import WorkBuddyTravelPage
from .plugins.v2free import V2freePage
from .plugins.workbuddy import WorkBuddyPage
from .scheduler import Scheduler
from .sites import SITES, site_name
from .theme import make_app_icon
from .updater import UpdateDialog, UpdateManager
from .widgets import make_button


class MainWindow(QMainWindow):
    def __init__(self, settings, parent: QWidget | None = None):
        super().__init__(parent)
        self.settings = settings
        self.setWindowTitle(APP_DISPLAY_NAME)
        self.setWindowIcon(make_app_icon())
        self.resize(1180, 800)
        self.setMinimumSize(1020, 680)

        self.pages: list[SitePage] = []
        self._page_by_key: dict[str, QWidget] = {}
        self._all_signing = False
        self._quitting = False
        self._update_prompted = False
        self.update_dialog: UpdateDialog | None = None

        self._build_pages()
        self._build_ui()
        self._build_tray()

        self.update_manager = UpdateManager(self)
        self.update_manager.state_changed.connect(self._on_update_state)
        self._refresh_version_chip()

        for page in self.pages:
            page.loginExpired.connect(self._on_login_expired)

        self.scheduler = Scheduler(settings, lambda: self.pages, self)
        self.scheduler.start()

        self._retry_timer = QTimer(self)
        self._retry_timer.setInterval(60_000)
        self._retry_timer.timeout.connect(self._on_retry_tick)
        self._retry_timer.start()

        self._select_start_page()
        QTimer.singleShot(2500, self._startup_checks)

    # ------------------------------------------------------------------ 页面
    def _build_pages(self) -> None:
        self.workbuddy_page = WorkBuddyPage(self)
        self.travel_page = WorkBuddyTravelPage(self)
        self.doubao_page = DoubaoPage(self)
        self.traecn_page = TraeCnPage(self)
        self.tieba_page = BaiduTiebaPage(self)
        self.pojie_page = Pojie52Page(self)
        self.nav2345_page = Nav2345Page(self)
        self.v2free_page = V2freePage(self)
        self.pages = [
            self.workbuddy_page, self.travel_page, self.doubao_page, self.traecn_page,
            self.tieba_page, self.pojie_page, self.nav2345_page, self.v2free_page,
        ]
        self.settings_page = SettingsTab(self)
        self.settings_page.main_window = self
        self.guide_page = GuidePage(self.pages, self)

    def _build_ui(self) -> None:
        central = QWidget()
        self.setCentralWidget(central)
        root = QHBoxLayout(central)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # 侧边导航
        sidebar = QWidget()
        sidebar.setObjectName("sidebar")
        sidebar.setFixedWidth(236)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 16, 16, 14)
        side.setSpacing(6)

        brand = QLabel(APP_DISPLAY_NAME)
        brand.setObjectName("brandTitle")
        side.addWidget(brand)
        brand_sub = QLabel("多站点 ｜ 多账号")
        brand_sub.setObjectName("brandSub")
        side.addWidget(brand_sub)
        side.addSpacing(10)

        self.nav = QListWidget()
        self.nav.setObjectName("navList")
        self.nav.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.nav.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self.stack = QStackedWidget()
        self.stack.setObjectName("contentArea")

        entries: list[tuple[str, str, QWidget]] = [(site, SITES[site]["name"], page) for site, page in (
            ("workbuddy", self.workbuddy_page),
            ("wbtravel", self.travel_page),
            ("doubao", self.doubao_page),
            ("traecn", self.traecn_page),
            ("tieba", self.tieba_page),
            ("pojie52", self.pojie_page),
            ("nav2345", self.nav2345_page),
            ("v2free", self.v2free_page),
        )]
        entries.append(("settings", "设置", self.settings_page))
        entries.append(("guide", "使用说明", self.guide_page))

        for key, label, page in entries:
            item = QListWidgetItem(label)
            item.setSizeHint(QSize(0, 40))
            item.setData(Qt.ItemDataRole.UserRole, key)
            self.nav.addItem(item)
            self.stack.addWidget(page)
            self._page_by_key[key] = page

        self.nav.currentRowChanged.connect(self._on_nav_changed)
        side.addWidget(self.nav, 1)

        self.btn_sign_all = make_button("一键签到已登录账号", primary=True)
        self.btn_sign_all.setToolTip("只处理当前已登录的站点和账号，逐个串行执行")
        self.btn_sign_all.clicked.connect(self.on_all_sign_clicked)
        side.addWidget(self.btn_sign_all)

        divider = QFrame()
        divider.setObjectName("sideDivider")
        divider.setFixedHeight(1)
        side.addWidget(divider)

        note = QLabel("每日定时 ｜ 后台托盘")
        note.setObjectName("sideNote")
        side.addWidget(note)
        self.version_chip = QPushButton("")
        self.version_chip.setObjectName("versionChip")
        self.version_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.version_chip.setToolTip("点击检查版本更新")
        self.version_chip.clicked.connect(self.open_update_dialog)
        side.addWidget(self.version_chip)

        root.addWidget(sidebar)
        root.addWidget(self.stack, 1)

    def _select_start_page(self) -> None:
        key = self.settings.get("start_page", "workbuddy") or "workbuddy"
        if key not in self._page_by_key:
            key = "workbuddy"
        rows = [self.nav.item(i).data(Qt.ItemDataRole.UserRole) for i in range(self.nav.count())]
        if key in rows:
            self.nav.setCurrentRow(rows.index(key))

    def _on_nav_changed(self, row: int) -> None:
        page = self.stack.widget(row)
        if page is None:
            return
        self.stack.setCurrentIndex(row)
        key = self.nav.item(row).data(Qt.ItemDataRole.UserRole)
        try:
            self.settings.set_state("last_open_site", str(key))
        except Exception:
            pass
        if isinstance(page, SitePage):
            page.on_shown()

    # ------------------------------------------------------------------ 托盘
    def _build_tray(self) -> None:
        self.tray: QSystemTrayIcon | None = None
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        tray = QSystemTrayIcon(make_app_icon(), self)
        tray.setToolTip(APP_DISPLAY_NAME)
        menu = QMenu()
        act_show = QAction("显示主界面", self)
        act_show.triggered.connect(self.show_from_tray)
        menu.addAction(act_show)
        act_sign = QAction("一键签到已登录账号", self)
        act_sign.triggered.connect(self.on_all_sign_clicked)
        menu.addAction(act_sign)
        menu.addSeparator()
        act_quit = QAction("退出", self)
        act_quit.triggered.connect(self.quit_application)
        menu.addAction(act_quit)
        tray.setContextMenu(menu)
        tray.activated.connect(self._on_tray_activated)
        tray.show()
        self.tray = tray

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick):
            self.show_from_tray()

    def show_from_tray(self) -> None:
        self.showNormal()
        self.raise_()
        self.activateWindow()

    def _notify(self, title: str, message: str) -> None:
        if self.tray is not None:
            self.tray.showMessage(title, message, QSystemTrayIcon.MessageIcon.Information, 6000)

    def _on_login_expired(self, message: str) -> None:
        if self.settings.get_bool("tray_login_alert"):
            self._notify(APP_DISPLAY_NAME, message)

    # ------------------------------------------------------------------ 关闭
    def closeEvent(self, event: QCloseEvent) -> None:
        if self._quitting:
            event.accept()
            return
        if self.settings.get_bool("close_to_tray") and self.tray is not None:
            event.ignore()
            self.hide()
            return
        self.quit_application()
        event.accept()

    def quit_application(self) -> None:
        self._quitting = True
        try:
            self.scheduler.stop()
            self._retry_timer.stop()
        except Exception:
            pass
        if self.tray is not None:
            self.tray.hide()
        QApplication.quit()

    # ------------------------------------------------------------------ 定时 / 重试 / 启动
    def _page_has_logged_in(self, page: SitePage) -> bool:
        accounts = runtime.accounts().accounts(getattr(page, "site_id", ""))
        return any(a.get("logged_in") and not a.get("auth_expired") for a in accounts)

    def _on_retry_tick(self) -> None:
        for page in self.pages:
            try:
                page.retry_due()
            except Exception:
                pass

    def _startup_checks(self) -> None:
        if self.settings.get_bool("auto_sign_on_start"):
            QTimer.singleShot(1200, self._auto_sign_on_start)
        if self.settings.get_bool("check_update_on_start"):
            QTimer.singleShot(600, self.update_manager.check)

    # ------------------------------------------------------------------ 版本更新
    def _refresh_version_chip(self) -> None:
        m = self.update_manager
        chip = getattr(self, "version_chip", None)
        if chip is None:
            return
        if m.available():
            latest = m.latest_version()
            chip.setText(f"V{APP_VERSION}  •  发现新版本 V{latest}")
            chip.setProperty("update", "true")
            chip.setToolTip(f"发现新版本 V{latest}，点击查看并立即更新")
        else:
            chip.setText(f"自动签到助手 V{APP_VERSION}")
            chip.setProperty("update", "false")
            tip = "点击检查版本更新"
            if m.error:
                tip = f"检查更新失败：{m.error}（点击重试）"
            elif m.checked and m.info:
                tip = f"当前已是最新版本 V{APP_VERSION}（点击重新检查）"
            chip.setToolTip(tip)
        chip.style().unpolish(chip)
        chip.style().polish(chip)

    def _on_update_state(self) -> None:
        m = self.update_manager
        self._refresh_version_chip()
        if hasattr(self, "settings_page"):
            try:
                self.settings_page.refresh_update_status(m)
            except Exception:
                pass
        if self.update_dialog is not None:
            self.update_dialog.refresh()
        if (
            m.available()
            and not m.checking
            and not m.downloading
            and not self._update_prompted
            and not self._quitting
        ):
            self._update_prompted = True
            if self.isVisible():
                self.open_update_dialog()
            else:
                self._notify(
                    "发现新版本",
                    f"最新版本 V{m.latest_version()}，打开主界面点击左下角版本号即可更新",
                )

    def open_update_dialog(self) -> None:
        if self.update_dialog is None:
            self.update_dialog = UpdateDialog(self.update_manager, self)
        self.update_dialog.show_and_check()

    def _auto_sign_on_start(self) -> None:
        started = False
        for page in self.pages:
            if self._page_has_logged_in(page) and not page.is_busy():
                page.run_command(page.auto_command())
                started = True
        if started:
            self._notify(APP_DISPLAY_NAME, "已开启开机自动签到：正在后台签到全部账号")

    # ------------------------------------------------------------------ 一键签到
    @staticmethod
    def _failed_count(summary: str) -> int:
        m = re.search(r"失败\s*(\d+)", summary or "")
        return int(m.group(1)) if m else 0

    def on_all_sign_clicked(self) -> None:
        if self._all_signing:
            return
        targets = [p for p in self.pages if self._page_has_logged_in(p) and not p.is_busy()]
        if not targets:
            self._notify(APP_DISPLAY_NAME, "当前没有已登录账号，请先完成账号登录")
            return
        self._all_signing = True
        total = len(targets)
        state = {"ok": 0, "fail": 0}

        def step(index: int) -> None:
            if index >= total:
                self._all_signing = False
                msg = f"已处理 {total} 个站点：成功 {state['ok']}，失败 {state['fail']}"
                self._notify("一键签到完成", msg)
                return
            page = targets[index]

            def done(summary: str) -> None:
                if self._failed_count(summary) > 0:
                    state["fail"] += 1
                else:
                    state["ok"] += 1
                QTimer.singleShot(0, lambda: step(index + 1))

            page.run_command("sign", on_finished=done)

        step(0)
