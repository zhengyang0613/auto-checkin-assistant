"""首页：版本检测与更新 + 站点概览 + 快捷入口."""

from __future__ import annotations

import os

from PySide6.QtCore import Qt, QTimer, QUrl
from PySide6.QtGui import QColor, QDesktopServices
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QHBoxLayout, QHeaderView, QLabel, QProgressBar,
    QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import APP_VERSION, runtime
from .sites import NAV_ORDER, SITES
from .store import today_text
from .tasks import describe_next_run
from .updater import RELEASES_URL, UpdateManager, apply_update_and_restart, is_frozen
from .widgets import (
    link_button, make_button, make_card, make_label, make_page_header, make_section_card,
    repolish,
)


class HomePage(QWidget):
    """首页：版本与更新卡片在最上方，下方是站点概览."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.main_window = None
        self.manager: UpdateManager | None = None
        self._pending_install = False
        self._installing = False
        self._loading = False
        self._build_ui()
        self._load_settings()
        self.refresh_overview()
        self.refresh_update_card()

    # ------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        outer.addWidget(scroll)

        body = QWidget()
        root = QVBoxLayout(body)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)
        scroll.setWidget(body)

        root.addWidget(make_page_header(
            "首页",
            f"当前版本 V{APP_VERSION} · 版本检测与一键更新、站点概览、快捷操作",
        ))

        # ---- 版本与更新 ---------------------------------------------------
        card, lay = make_card()
        lay.addWidget(make_section_card(
            "版本与更新",
            "启动时自动检查 GitHub 最新版本；发现新版本可一键下载并原地覆盖安装，无需重新下载安装包",
        ))
        ver_row = QHBoxLayout()
        ver_row.setSpacing(16)
        ver_row.setContentsMargins(0, 4, 0, 4)
        self.ver_current = QLabel(f"V{APP_VERSION}")
        self.ver_current.setObjectName("homeVersionBig")
        self.ver_current.setToolTip("当前安装版本")
        ver_row.addWidget(self.ver_current, 0, Qt.AlignmentFlag.AlignVCenter)

        info_col = QVBoxLayout()
        info_col.setSpacing(3)
        self.ver_title = QLabel("尚未检查更新")
        self.ver_title.setObjectName("homeUpdateTitle")
        self.ver_latest = QLabel("最新版本：查询中...")
        self.ver_latest.setObjectName("statusText")
        info_col.addWidget(self.ver_title)
        info_col.addWidget(self.ver_latest)
        ver_row.addLayout(info_col, 1)

        self.ver_badge = QLabel("未检查")
        self.ver_badge.setObjectName("homeBadge")
        self.ver_badge.setProperty("kind", "neutral")
        ver_row.addWidget(self.ver_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        lay.addLayout(ver_row)

        self.ver_progress = QProgressBar()
        self.ver_progress.setObjectName("homeProgress")
        self.ver_progress.setTextVisible(False)
        self.ver_progress.setRange(0, 100)
        self.ver_progress.setValue(0)
        self.ver_progress.setVisible(False)
        lay.addWidget(self.ver_progress)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.btn_check_update = make_button("检查更新")
        self.btn_check_update.clicked.connect(self._on_check_update)
        self.btn_update = make_button("立即更新", primary=True)
        self.btn_update.clicked.connect(self._on_update_clicked)
        self.btn_changelog = make_button("查看更新日志")
        self.btn_changelog.clicked.connect(self._open_release_notes)
        btn_row.addWidget(self.btn_check_update)
        btn_row.addWidget(self.btn_update)
        btn_row.addWidget(self.btn_changelog)
        btn_row.addStretch(1)
        lay.addLayout(btn_row)

        self.chk_autocheck = QCheckBox("启动时自动检查版本更新（发现新版本时自动弹出更新面板）")
        self.chk_autocheck.toggled.connect(self._on_toggle_autocheck)
        lay.addWidget(self.chk_autocheck)

        self.ver_msg = QLabel("")
        self.ver_msg.setObjectName("statusText")
        self.ver_msg.setWordWrap(True)
        lay.addWidget(self.ver_msg)
        root.addWidget(card)

        # ---- 站点概览 -----------------------------------------------------
        card2, lay2 = make_card()
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(make_section_card("站点概览", "各站点登录与今日签到状态（来自本机账号记录）"), 1)
        btn_refresh = make_button("刷新概览")
        btn_refresh.clicked.connect(self.refresh_overview)
        self.btn_sign_all = make_button("一键签到已登录账号", primary=True)
        self.btn_sign_all.clicked.connect(self._on_sign_all)
        head.addWidget(btn_refresh)
        head.addWidget(self.btn_sign_all)
        lay2.addLayout(head)

        self.overview_summary = QLabel("")
        self.overview_summary.setObjectName("statusText")
        self.overview_summary.setWordWrap(True)
        lay2.addWidget(self.overview_summary)

        self.overview_table = QTableWidget(0, 4)
        self.overview_table.setHorizontalHeaderLabels(["站点", "已登录账号", "今日状态", "操作"])
        self.overview_table.verticalHeader().setVisible(False)
        self.overview_table.verticalHeader().setDefaultSectionSize(40)
        self.overview_table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.overview_table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.overview_table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.overview_table.setShowGrid(False)
        header = self.overview_table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.overview_table.setColumnWidth(1, 100)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.overview_table.setColumnWidth(2, 150)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.overview_table.setColumnWidth(3, 80)
        self.overview_table.setMinimumHeight(40 + 40 * len(NAV_ORDER) + 4)
        lay2.addWidget(self.overview_table)
        root.addWidget(card2)

        # ---- 快捷概览 -----------------------------------------------------
        card3, lay3 = make_card()
        lay3.addWidget(make_section_card("任务与日志", "计划任务和运行记录概览"))
        quick_row = QHBoxLayout()
        quick_row.setSpacing(8)
        self.quick_stats = QLabel("")
        self.quick_stats.setObjectName("statusText")
        self.quick_stats.setWordWrap(True)
        quick_row.addWidget(self.quick_stats, 1)
        btn_tasks = make_button("打开定时任务")
        btn_tasks.clicked.connect(lambda: self._navigate("tasks"))
        btn_runs = make_button("查看运行日志")
        btn_runs.clicked.connect(lambda: self._navigate("runs"))
        quick_row.addWidget(btn_tasks)
        quick_row.addWidget(btn_runs)
        lay3.addLayout(quick_row)
        root.addWidget(card3)

        root.addStretch(1)

    # ------------------------------------------------------------- 基础
    def _load_settings(self) -> None:
        self._loading = True
        self.chk_autocheck.setChecked(runtime.settings().get_bool("check_update_on_start"))
        self._loading = False

    def _on_toggle_autocheck(self, checked: bool) -> None:
        if self._loading:
            return
        runtime.settings().set("check_update_on_start", checked)

    def _navigate(self, key: str) -> None:
        mw = self.main_window
        if mw is not None and hasattr(mw, "navigate_to"):
            mw.navigate_to(key)

    def _scheduler(self):
        mw = self.main_window
        return getattr(mw, "scheduler", None) if mw is not None else None

    def on_shown(self) -> None:
        self.refresh_overview()
        self.refresh_update_card()

    # ------------------------------------------------------------- 版本与更新
    def bind_update_manager(self, manager: UpdateManager) -> None:
        self.manager = manager
        manager.state_changed.connect(self.refresh_update_card)
        manager.download_finished.connect(self._on_download_finished)
        self.refresh_update_card()

    def _set_badge(self, text: str, kind: str) -> None:
        self.ver_badge.setText(text)
        self.ver_badge.setProperty("kind", kind)
        repolish(self.ver_badge)

    def _on_check_update(self) -> None:
        if self.manager is None:
            return
        if not self.manager.downloading:
            self.manager.check()

    def _on_update_clicked(self) -> None:
        m = self.manager
        if m is None or self._installing or self._pending_install or m.checking or m.downloading:
            return
        if not m.available():
            if not m.checked or m.error:
                m.check()
            return
        if not is_frozen():
            # 源码运行模式无法原地覆盖，打开发布页
            self._open_release_notes()
            return
        if m.installer and os.path.isfile(m.installer):
            self._install_now(m.installer)
            return
        self._pending_install = True
        m.start_download()

    def _on_download_finished(self, ok: bool, payload: str) -> None:
        if not self._pending_install:
            return
        self._pending_install = False
        if ok and payload:
            QTimer.singleShot(200, lambda: self._install_now(payload))

    def _install_now(self, installer_path: str) -> None:
        if self._installing:
            return
        ok, msg = apply_update_and_restart(installer_path)
        if not ok:
            if self.manager is not None:
                self.manager.error = msg
            self.refresh_update_card()
            return
        self._installing = True
        self.ver_title.setText("正在安装更新...")
        self.ver_msg.setText("下载完成，正在退出并安装更新，程序会自动重启...")
        self._set_badge("正在安装", "checking")
        QTimer.singleShot(900, self._quit_app)

    def _quit_app(self) -> None:
        mw = self.main_window
        if mw is not None and hasattr(mw, "quit_application"):
            mw.quit_application()
        else:
            from PySide6.QtWidgets import QApplication
            QApplication.quit()

    def _open_release_notes(self) -> None:
        url = RELEASES_URL
        if self.manager is not None and self.manager.info:
            url = str(self.manager.info.get("html_url") or RELEASES_URL)
        QDesktopServices.openUrl(QUrl(url))

    def refresh_update_card(self) -> None:
        m = self.manager
        if self._installing:
            return
        if m is None:
            self._set_badge("未检查", "neutral")
            self.ver_title.setText("尚未检查更新")
            self.ver_latest.setText("最新版本：—")
            self.btn_check_update.setEnabled(True)
            self.btn_update.setEnabled(False)
            self.ver_msg.setText("")
            return

        if m.downloading:
            done, total = m.done_bytes, m.total_bytes
            pct = int(done * 100 / total) if total else 0
            self.ver_progress.setVisible(True)
            if total:
                self.ver_progress.setRange(0, 100)
                self.ver_progress.setValue(max(0, min(100, pct)))
            else:
                self.ver_progress.setRange(0, 0)
            self._set_badge("下载中", "checking")
            self.ver_title.setText(f"正在下载新版本 V{m.latest_version()}（{pct}%）" if total else "正在下载新版本...")
            self.ver_latest.setText(f"最新版本：V{m.latest_version()}")
            self.btn_check_update.setEnabled(False)
            self.btn_update.setEnabled(False)
            self.btn_update.setText(f"正在下载 {pct}%" if total else "正在下载...")
            if total:
                self.ver_msg.setText(f"已下载 {done / 1048576:.1f} MB / {total / 1048576:.1f} MB，完成后将自动安装并重启")
            else:
                self.ver_msg.setText(f"已下载 {done / 1048576:.1f} MB")
            return

        self.ver_progress.setVisible(False)
        self.btn_check_update.setEnabled(not m.checking)

        if m.checking:
            self._set_badge("检查中", "checking")
            self.ver_title.setText("正在检查最新版本...")
            self.ver_latest.setText("最新版本：检查中...")
            self.btn_update.setEnabled(False)
            self.btn_update.setText("立即更新")
            self.ver_msg.setText("")
            return

        if m.error and not m.available():
            self._set_badge("检查失败", "error")
            self.ver_title.setText("检查更新失败")
            self.ver_latest.setText(f"最新版本：V{m.latest_version()}" if m.info else "最新版本：未知")
            self.btn_check_update.setText("重试检查")
            self.btn_update.setEnabled(False)
            self.btn_update.setText("立即更新")
            self.ver_msg.setText(m.error)
            return

        self.btn_check_update.setText("检查更新")
        if m.available() and m.info:
            latest = m.latest_version()
            self._set_badge("发现新版本", "warn")
            self.ver_title.setText(f"发现新版本 V{latest}")
            sub = f"最新版本：V{latest}"
            published = str(m.info.get("published_at") or "")[:10]
            if published:
                sub += f"　·　{published} 发布"
            if m.info.get("asset_size"):
                sub += f"　·　{float(m.info['asset_size']) / 1048576:.1f} MB"
            self.ver_latest.setText(sub)
            if m.installer and os.path.isfile(m.installer) and is_frozen():
                self.btn_update.setEnabled(True)
                self.btn_update.setText("立即安装更新")
                self.ver_msg.setText("安装包已下载就绪，点击后程序会退出、静默覆盖安装并自动重启。")
            elif is_frozen():
                self.btn_update.setEnabled(True)
                self.btn_update.setText("立即更新")
                self.ver_msg.setText("点击「立即更新」下载安装包并自动覆盖当前版本，账号与配置全部保留。")
            else:
                self.btn_update.setEnabled(True)
                self.btn_update.setText("打开发布页下载")
                self.ver_msg.setText("当前为源码运行模式，无法原地覆盖更新，点击将打开发布页下载安装包。")
            if m.error:
                self.ver_msg.setText(m.error)
            return

        # 已是最新 / 尚未检查
        self.btn_update.setEnabled(False)
        self.btn_update.setText("立即更新")
        if m.checked and m.info:
            self._set_badge("已是最新版本", "ok")
            self.ver_title.setText("当前已是最新版本")
            self.ver_latest.setText(f"最新版本：V{m.latest_version() or APP_VERSION}")
            self.ver_msg.setText("")
        else:
            self._set_badge("未检查", "neutral")
            self.ver_title.setText("尚未检查更新")
            self.ver_latest.setText("最新版本：—")
            self.ver_msg.setText("点击「检查更新」查询 GitHub 最新版本。")

    # ------------------------------------------------------------- 站点概览
    def refresh_overview(self) -> None:
        today = today_text()
        self.overview_table.setRowCount(0)
        self.overview_table.setRowCount(len(NAV_ORDER))
        logged_sites = 0
        logged_accounts = 0
        checked_accounts = 0
        for row, site in enumerate(NAV_ORDER):
            accounts = runtime.accounts().accounts(site)
            logged = [a for a in accounts if a.get("logged_in") and not a.get("auth_expired")]
            checked = [
                a for a in logged
                if a.get("today_checked") is True or str(a.get("last_sign_date") or "") == today
            ]
            logged_sites += 1 if logged else 0
            logged_accounts += len(logged)
            checked_accounts += len(checked)

            name_item = QTableWidgetItem(str(SITES.get(site, {}).get("name") or site))
            self.overview_table.setItem(row, 0, name_item)

            count_text = f"{len(logged)} / {len(accounts)}" if len(accounts) > 1 else (str(len(logged)) if logged else "0")
            count_item = QTableWidgetItem(count_text)
            count_item.setToolTip(f"已登录账号 {len(logged)} 个，共 {len(accounts)} 个账号")
            self.overview_table.setItem(row, 1, count_item)

            if not logged:
                status_text, color = "未登录", "#9AA3B2"
            elif len(checked) == len(logged):
                status_text, color = "今日已签到", "#16A34A"
            elif checked:
                status_text, color = f"部分已签（{len(checked)}/{len(logged)}）", "#D97706"
            elif any(a.get("today_checked") is False for a in logged):
                status_text, color = "今日未签到", "#D97706"
            else:
                status_text, color = "待查询", "#6B7280"
            status_item = QTableWidgetItem(status_text)
            status_item.setForeground(QColor(color))
            self.overview_table.setItem(row, 2, status_item)

            ops = QWidget()
            op_lay = QHBoxLayout(ops)
            op_lay.setContentsMargins(0, 0, 0, 0)
            btn = link_button("去查看")
            btn.clicked.connect(lambda _=False, s=site: self._navigate(s))
            op_lay.addWidget(btn)
            op_lay.addStretch(1)
            self.overview_table.setCellWidget(row, 3, ops)

        total_sites = len(NAV_ORDER)
        self.overview_summary.setText(
            f"已登录 {logged_sites} / {total_sites} 个站点　·　已登录账号 {logged_accounts} 个　·　"
            f"今日已签到账号 {checked_accounts} 个"
        )
        # 任务 / 日志概览
        try:
            task_total, task_enabled = runtime.tasks().count()
            stats = runtime.runs().stats()
            tasks = runtime.tasks().all()
            next_text = ""
            upcoming = []
            for task in tasks:
                if task.get("enabled"):
                    nxt = describe_next_run(task.get("schedule"))
                    if nxt:
                        upcoming.append((nxt, task.get("name") or ""))
            if upcoming:
                nxt, tname = sorted(upcoming)[0]
                next_text = f"　·　下次计划执行：{nxt}（{tname}）"
            self.quick_stats.setText(
                f"计划任务 {task_total} 个（启用 {task_enabled} 个）{next_text}　·　"
                f"运行记录 {stats['total']} 条（成功 {stats['ok']}，失败 {stats['fail']}）"
            )
        except Exception:
            self.quick_stats.setText("")

    def _on_sign_all(self) -> None:
        scheduler = self._scheduler()
        if scheduler is None:
            return
        started, msg = scheduler.run_quick_all(trigger="manual")
        if not started:
            from PySide6.QtWidgets import QMessageBox
            QMessageBox.information(self, "无法执行", msg)

