"""主窗口（MainWindow 复刻）：侧边导航 + 页面栈 + 系统托盘 + 一键签到 + 定时."""

from __future__ import annotations

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QAction, QCloseEvent
from PySide6.QtWidgets import (
    QApplication, QFrame, QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QMainWindow,
    QMenu, QPushButton, QStackedWidget, QSystemTrayIcon, QVBoxLayout, QWidget,
)

from . import APP_DISPLAY_NAME, APP_VERSION, runtime
from .home_page import HomePage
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
from .runlogs_page import RunLogsPage
from .scheduler import Scheduler
from .sites import SITES
from .tasks_page import TasksPage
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
        self._quitting = False
        self._update_prompted = False
        self.update_dialog: UpdateDialog | None = None

        self._build_pages()
        self._build_ui()
        self._build_tray()

        self.update_manager = UpdateManager(self)
        self.update_manager.state_changed.connect(self._on_update_state)
        self.home_page.bind_update_manager(self.update_manager)
        self._refresh_version_chip()

        for page in self.pages:
            page.loginExpired.connect(self._on_login_expired)

        self.scheduler = Scheduler(settings, lambda: self.pages, self)
        self.scheduler.run_recorded.connect(self.runs_page.on_record)
        self.scheduler.run_finished.connect(self._on_run_finished)
        self.scheduler.start()

        self._select_start_page()
        QTimer.singleShot(2500, self._startup_checks)

    # ------------------------------------------------------------------ 页面
    def _build_pages(self) -> None:
        self.home_page = HomePage(self)
        self.home_page.main_window = self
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
        self.tasks_page = TasksPage(self)
        self.tasks_page.main_window = self
        self.runs_page = RunLogsPage(self)
        self.runs_page.main_window = self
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

        entries: list[tuple[str, str, QWidget]] = [("home", "首页", self.home_page)]
        entries += [(site, SITES[site]["name"], page) for site, page in (
            ("workbuddy", self.workbuddy_page),
            ("wbtravel", self.travel_page),
            ("doubao", self.doubao_page),
            ("traecn", self.traecn_page),
            ("tieba", self.tieba_page),
            ("pojie52", self.pojie_page),
            ("nav2345", self.nav2345_page),
            ("v2free", self.v2free_page),
        )]
        entries.append(("tasks", "定时任务", self.tasks_page))
        entries.append(("runs", "运行日志", self.runs_page))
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

        note = QLabel("定时任务 ｜ 后台托盘")
        note.setObjectName("sideNote")
        side.addWidget(note)
        self.version_chip = QPushButton("")
        self.version_chip.setObjectName("versionChip")
        self.version_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self.version_chip.setToolTip("点击回到首页查看版本检测与更新")
        self.version_chip.clicked.connect(self._on_version_chip_clicked)
        side.addWidget(self.version_chip)

        root.addWidget(sidebar)
        root.addWidget(self.stack, 1)

    def _select_start_page(self) -> None:
        key = self.settings.get("start_page", "home") or "home"
        if key not in self._page_by_key:
            key = "home"
        self.navigate_to(key)

    def navigate_to(self, key: str) -> None:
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
        on_shown = getattr(page, "on_shown", None)
        if callable(on_shown):
            try:
                on_shown()
            except Exception:
                pass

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
        except Exception:
            pass
        if self.tray is not None:
            self.tray.hide()
        QApplication.quit()

    # ------------------------------------------------------------------ 定时 / 重试 / 启动
    def _page_has_logged_in(self, page: SitePage) -> bool:
        accounts = runtime.accounts().accounts(getattr(page, "site_id", ""))
        return any(a.get("logged_in") and not a.get("auth_expired") for a in accounts)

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
            tip = "点击回到首页检查版本更新"
            if m.error:
                tip = f"检查更新失败：{m.error}（点击回首页重试）"
            elif m.checked and m.info:
                tip = f"当前已是最新版本 V{APP_VERSION}（点击回首页重新检查）"
            chip.setToolTip(tip)
        chip.style().unpolish(chip)
        chip.style().polish(chip)

    def _on_version_chip_clicked(self) -> None:
        self.navigate_to("home")
        m = self.update_manager
        if not m.checking and not m.checked and not m.downloading:
            m.check()

    def _on_update_state(self) -> None:
        m = self.update_manager
        self._refresh_version_chip()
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
                    f"最新版本 V{m.latest_version()}，打开主界面→首页即可一键更新",
                )

    def open_update_dialog(self) -> None:
        if self.update_dialog is None:
            self.update_dialog = UpdateDialog(self.update_manager, self)
        self.update_dialog.show_and_check()

    def _auto_sign_on_start(self) -> None:
        started, _msg = self.scheduler.run_quick_all(
            trigger="startup", name="开机自动签到", command_mode="auto"
        )
        if started:
            self._notify(APP_DISPLAY_NAME, "已开启开机自动签到：正在后台签到全部账号")

    def _on_run_finished(self, _record: dict) -> None:
        QTimer.singleShot(0, self._refresh_after_run)

    def _refresh_after_run(self) -> None:
        try:
            self.home_page.refresh_overview()
        except Exception:
            pass
        try:
            self.tasks_page.refresh_table()
        except Exception:
            pass

    # ------------------------------------------------------------------ 一键签到
    def on_all_sign_clicked(self) -> None:
        started, msg = self.scheduler.run_quick_all(trigger="manual")
        if not started:
            self._notify(APP_DISPLAY_NAME, msg)
            return

        def done(record: dict) -> None:
            try:
                self.scheduler.run_finished.disconnect(done)
            except Exception:
                pass
            title = "一键签到完成" if record.get("ok") else "一键签到完成（有失败）"
            self._notify(title, str(record.get("summary") or ""))

        self.scheduler.run_finished.connect(done)
