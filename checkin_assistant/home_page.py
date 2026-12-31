"""首页：站点概览和任务、运行日志入口。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QHBoxLayout, QHeaderView, QLabel,
    QScrollArea, QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import runtime
from .sites import NAV_ORDER, SITES
from .store import today_text
from .tasks import describe_next_run
from .widgets import link_button, make_button, make_card, make_label, make_section_card


class HomePage(QWidget):
    """汇总站点签到进度、计划任务和运行记录。"""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.main_window = None
        self._build_ui()
        self.refresh_overview()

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

        root.addWidget(make_label("首页", "pageTitle", wrap=False))

        # ---- 站点概览 -----------------------------------------------------
        overview_card, overview_layout = make_card()
        head = QHBoxLayout()
        head.setSpacing(8)
        head.addWidget(make_section_card("站点概览"), 1)
        btn_refresh = make_button("刷新概览")
        btn_refresh.clicked.connect(self.refresh_overview)
        self.btn_sign_all = make_button("一键签到已登录账号", primary=True)
        self.btn_sign_all.clicked.connect(self._on_sign_all)
        head.addWidget(btn_refresh)
        head.addWidget(self.btn_sign_all)
        overview_layout.addLayout(head)

        self.overview_summary = QLabel("")
        self.overview_summary.setObjectName("statusText")
        self.overview_summary.setWordWrap(True)
        overview_layout.addWidget(self.overview_summary)

        self.overview_table = QTableWidget(0, 4)
        self.overview_table.setHorizontalHeaderLabels(["站点", "已登录账号", "今日状态", "操作"])
        self.overview_table.verticalHeader().setVisible(False)
        row_height = 34
        self.overview_table.verticalHeader().setDefaultSectionSize(row_height)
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
        self.overview_table.setMinimumHeight(34 + row_height * len(NAV_ORDER) + 4)
        overview_layout.addWidget(self.overview_table)
        root.addWidget(overview_card)

        # ---- 快捷概览 -----------------------------------------------------
        quick_card, quick_layout = make_card()
        quick_layout.addWidget(make_section_card("任务与日志"))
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
        quick_layout.addLayout(quick_row)
        root.addWidget(quick_card)

        root.addStretch(1)

    # ------------------------------------------------------------- 基础
    def _navigate(self, key: str) -> None:
        mw = self.main_window
        if mw is not None and hasattr(mw, "navigate_to"):
            mw.navigate_to(key)

    def _scheduler(self):
        mw = self.main_window
        return getattr(mw, "scheduler", None) if mw is not None else None

    def on_shown(self) -> None:
        self.refresh_overview()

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

