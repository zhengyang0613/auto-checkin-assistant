"""运行日志页面（执行结果查看 + 详情 + 错误处理）."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QStackedWidget, QTableWidget,
    QTableWidgetItem, QVBoxLayout, QWidget,
)

from . import runtime
from .history import (
    format_display_time, format_duration, trigger_label, trigger_text,
)
from .widgets import link_button, make_button, make_card, make_label, make_page_header

_STATUS_TEXT = {"ok": "运行成功", "fail": "运行失败", "running": "运行中"}
_STATUS_COLOR = {"ok": QColor("#16A34A"), "fail": QColor("#DC2626"), "running": QColor("#2563EB")}
_DETAIL_TEXT = {True: "成功", False: "失败", None: "等待中"}


def _status_color(status: str) -> QColor:
    return _STATUS_COLOR.get(status, QColor("#6B7280"))


class RunDetailDialog(QDialog):
    """一次运行的详细结果."""

    def __init__(self, record: dict, parent: QWidget | None = None, scheduler=None):
        super().__init__(parent)
        self.record = dict(record)
        self.scheduler = scheduler
        self.setObjectName("detailDialog")
        self.setWindowTitle("运行详情")
        self.setModal(True)
        self.setMinimumWidth(600)
        self.resize(640, 480)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(10)

        title = QLabel(f"运行详情 - {record.get('name') or '未命名任务'}")
        title.setObjectName("dialogTitle")
        root.addWidget(title)

        status = str(record.get("status") or "running")
        meta = QGridLayout()
        meta.setHorizontalSpacing(14)
        meta.setVerticalSpacing(6)
        meta.setColumnStretch(1, 1)

        rows = [
            ("任务名称", str(record.get("name") or "—")),
            ("目标应用", str(record.get("app_name") or "—")),
            ("触发方式", f"[{trigger_label(record.get('trigger') or 'manual')}]"),
            ("开始时间", str(record.get("started_at") or "—")),
            ("结束时间", str(record.get("finished_at") or "—")),
            ("耗时", format_duration(record.get("duration_ms"))),
        ]
        for idx, (key, value) in enumerate(rows):
            k = QLabel(key)
            k.setObjectName("formLabel")
            v = QLabel(value)
            v.setWordWrap(True)
            v.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            meta.addWidget(k, idx, 0)
            meta.addWidget(v, idx, 1)
        result_lbl = QLabel(_STATUS_TEXT.get(status, status))
        result_lbl.setStyleSheet(f"color:{_status_color(status).name()};font-weight:700;")
        k_res = QLabel("运行结果")
        k_res.setObjectName("formLabel")
        meta.addWidget(k_res, len(rows), 0)
        meta.addWidget(result_lbl, len(rows), 1)
        root.addLayout(meta)

        divider = QFrame()
        divider.setObjectName("formDivider")
        divider.setFixedHeight(1)
        root.addWidget(divider)

        summary = str(record.get("summary") or "")
        error = str(record.get("error") or "")
        if summary:
            sum_lbl = QLabel(f"结果摘要：{summary}")
            sum_lbl.setWordWrap(True)
            sum_lbl.setStyleSheet("color:#374151;")
            root.addWidget(sum_lbl)
        if error and error != summary:
            err_lbl = QLabel(f"错误信息：{error}")
            err_lbl.setWordWrap(True)
            err_lbl.setStyleSheet("color:#DC2626;")
            root.addWidget(err_lbl)

        details = list(record.get("details") or [])
        if details:
            sec = QLabel("各站点执行明细")
            sec.setObjectName("sectionTitle")
            root.addWidget(sec)
            table = QTableWidget(len(details), 3)
            table.setHorizontalHeaderLabels(["站点 / 任务", "结果", "说明"])
            table.verticalHeader().setVisible(False)
            table.verticalHeader().setDefaultSectionSize(34)
            table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
            table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
            table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            table.setShowGrid(False)
            header = table.horizontalHeader()
            header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            header.setSectionResizeMode(0, QHeaderView.ResizeMode.Fixed)
            table.setColumnWidth(0, 170)
            header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
            table.setColumnWidth(1, 70)
            header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
            for row, item in enumerate(details):
                name_item = QTableWidgetItem(str(item.get("name") or item.get("site") or ""))
                name_item.setToolTip(str(item.get("site") or ""))
                table.setItem(row, 0, name_item)
                ok = item.get("ok")
                res_item = QTableWidgetItem(_DETAIL_TEXT.get(ok, "等待中"))
                res_item.setForeground(QColor("#16A34A") if ok is True else QColor("#DC2626") if ok is False else QColor("#2563EB"))
                table.setItem(row, 1, res_item)
                msg = str(item.get("message") or "")
                msg_item = QTableWidgetItem(msg)
                msg_item.setToolTip(msg)
                table.setItem(row, 2, msg_item)
            table.setFixedHeight(min(260, 42 + 34 * len(details)))
            root.addWidget(table)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)
        task_id = str(record.get("task_id") or "")
        task = runtime.tasks().get(task_id) if task_id else None
        btn_rerun = make_button("重新运行")
        btn_rerun.setEnabled(self.scheduler is not None and (task is not None or not task_id))
        btn_rerun.clicked.connect(self._on_rerun)
        btn_close = make_button("关闭", primary=True)
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_rerun)
        btn_row.addWidget(btn_close)
        root.addLayout(btn_row)

    def _on_rerun(self) -> None:
        if self.scheduler is None:
            return
        rec = self.record
        task_id = str(rec.get("task_id") or "")
        if task_id:
            task = runtime.tasks().get(task_id)
            if task is not None:
                self.scheduler.run_task(task, trigger="manual")
        else:
            self.scheduler.run_quick_all(trigger="manual", name=str(rec.get("name") or "一键签到已登录账号"))
        self.accept()


class RunErrorDialog(QDialog):
    """运行错误处理：查看失败情况、切换自动重试、重试最近失败任务."""

    def __init__(self, parent: QWidget | None = None, scheduler=None):
        super().__init__(parent)
        self.scheduler = scheduler
        self.setObjectName("detailDialog")
        self.setWindowTitle("运行错误处理")
        self.setModal(True)
        self.setMinimumWidth(480)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(10)
        title = QLabel("运行错误处理")
        title.setObjectName("dialogTitle")
        root.addWidget(title)

        stats = runtime.runs().stats()
        info = QLabel(
            f"共 {stats['total']} 条运行记录：成功 {stats['ok']} 条，失败 {stats['fail']} 条。\n"
            "失败账号的自动重试：单个站点执行失败（如登录失效、网络异常）时，"
            "该站点页面会在 30 分钟后自动重试一次，可在下方开关控制。"
        )
        info.setWordWrap(True)
        info.setStyleSheet("color:#4B5563;")
        root.addWidget(info)

        settings = runtime.settings()
        chk = QCheckBox("启用失败自动重试（每 30 分钟）")
        chk.setChecked(settings.get_bool("auto_retry"))
        chk.toggled.connect(lambda checked: settings.set("auto_retry", checked))
        root.addWidget(chk)

        failed = runtime.runs().list()
        failed_records = [r for r in failed if r.get("status") == "fail"]
        if failed_records:
            last = failed_records[0]
            latest = QLabel(
                f"最近一次失败：{last.get('name') or '未命名任务'}（{format_display_time(last.get('started_at'))}）\n"
                f"原因：{last.get('summary') or last.get('error') or '未知'}"
            )
            latest.setWordWrap(True)
            latest.setStyleSheet("color:#B45309;background:#FFF7E6;border:1px solid #FADB9B;border-radius:8px;padding:8px 10px;")
            root.addWidget(latest)
        else:
            nodata = QLabel("目前没有失败的运行记录。")
            nodata.setStyleSheet("color:#16A34A;")
            root.addWidget(nodata)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_retry = make_button("重试最近失败任务")
        btn_retry.setEnabled(bool(failed_records) and self.scheduler is not None)
        btn_retry.clicked.connect(self._retry_last)
        btn_row.addWidget(btn_retry)
        btn_row.addStretch(1)
        btn_close = make_button("关闭", primary=True)
        btn_close.clicked.connect(self.accept)
        btn_row.addWidget(btn_close)
        root.addLayout(btn_row)

    def _retry_last(self) -> None:
        if self.scheduler is None:
            return
        records = [r for r in runtime.runs().list() if r.get("status") == "fail"]
        if not records:
            self.accept()
            return
        last = records[0]
        task_id = str(last.get("task_id") or "")
        task = runtime.tasks().get(task_id) if task_id else None
        if task is not None:
            self.scheduler.run_task(task, trigger="manual")
        else:
            self.scheduler.run_quick_all(trigger="manual", name=str(last.get("name") or "一键签到已登录账号"))
        self.accept()


class RunLogsPage(QWidget):
    """左侧导航「运行日志」页面."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.main_window = None
        self._rows: list[dict] = []
        self._build_ui()
        self.refresh_table()

    # ------------------------------------------------------------- UI
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        body = QWidget()
        root = QVBoxLayout(body)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(12)
        root.addWidget(make_page_header(
            "运行日志",
            "每次计划任务 / 手动运行 / 开机签到的执行结果（最多保留 500 条）；点击「查看」看各站点详细结果",
        ))
        outer.addWidget(body)

        card, lay = make_card()
        lay.setSpacing(12)

        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.title_label = QLabel("运行日志")
        self.title_label.setObjectName("sectionTitle")
        bar.addWidget(self.title_label)
        self.count_label = QLabel("")
        self.count_label.setObjectName("statusText")
        bar.addWidget(self.count_label)
        bar.addStretch(1)

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("searchBox")
        self.search_edit.setPlaceholderText("输入名称搜索")
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(lambda _: self.refresh_table())
        bar.addWidget(self.search_edit)

        self.filter_combo = QComboBox()
        self.filter_combo.setMinimumWidth(106)
        self.filter_combo.addItem("全部结果", "all")
        self.filter_combo.addItem("运行成功", "ok")
        self.filter_combo.addItem("运行失败", "fail")
        self.filter_combo.addItem("运行中", "running")
        self.filter_combo.currentIndexChanged.connect(lambda _: self.refresh_table())
        bar.addWidget(self.filter_combo)

        self.btn_error = make_button("运行错误处理")
        self.btn_error.clicked.connect(self._open_error_dialog)
        bar.addWidget(self.btn_error)

        self.btn_clear = make_button("清空日志")
        self.btn_clear.clicked.connect(self._clear_logs)
        bar.addWidget(self.btn_clear)
        lay.addLayout(bar)

        self.stack = QStackedWidget()
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["应用 / 任务", "开始时间", "触发方式", "运行结果", "操作"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setShowGrid(False)
        self.table.cellDoubleClicked.connect(self._on_double_click)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 110)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(3, 100)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(4, 74)
        self.stack.addWidget(self.table)

        empty = QWidget()
        empty_layout = QVBoxLayout(empty)
        empty_layout.addStretch(1)
        empty_title = make_label("还没有运行记录", "emptyHint")
        empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_sub = make_label("计划任务到点执行，或在「定时任务」页点「运行」后，这里会记录每次执行结果", "emptyHint")
        self.empty_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(empty_title)
        empty_layout.addWidget(self.empty_sub)
        empty_layout.addStretch(1)
        self.stack.addWidget(empty)
        lay.addWidget(self.stack)

        self.status_label = QLabel("")
        self.status_label.setObjectName("statusText")
        self.status_label.setWordWrap(True)
        lay.addWidget(self.status_label)
        root.addWidget(card, 1)

    # ------------------------------------------------------------- 数据
    def on_shown(self) -> None:
        self.refresh_table()

    def refresh_table(self) -> None:
        records = runtime.runs().list()
        stats = runtime.runs().stats()
        self.count_label.setText(f"共 {stats['total']} 条 · 成功 {stats['ok']} · 失败 {stats['fail']}")
        self.title_label.setText(f"运行日志 {stats['total']}")

        keyword = self.search_edit.text().strip().lower()
        mode = self.filter_combo.currentData() or "all"
        rows: list[dict] = []
        for rec in records:
            if mode != "all" and str(rec.get("status") or "") != mode:
                continue
            if keyword:
                hay = " ".join([
                    str(rec.get("name") or ""), str(rec.get("app_name") or ""),
                    str(rec.get("summary") or ""), trigger_text(rec),
                ]).lower()
                if keyword not in hay:
                    continue
            rows.append(rec)
        self._rows = rows
        self.table.setRowCount(0)
        self.table.setRowCount(len(rows))
        for row, rec in enumerate(rows):
            self._fill_row(row, rec)
        self.stack.setCurrentIndex(0 if rows else 1)
        if not rows:
            self.empty_sub.setText(
                "点击「定时任务」页的「运行」或到点自动执行后，这里会出现记录" if not records
                else "没有符合筛选条件的记录，试试清空搜索或切换筛选"
            )

    def _fill_row(self, row: int, rec: dict) -> None:
        name_item = QTableWidgetItem(str(rec.get("name") or "未命名任务"))
        name_item.setData(Qt.ItemDataRole.UserRole, rec.get("id"))
        name_item.setToolTip(f"{rec.get('name') or ''}\n{rec.get('summary') or ''}")
        self.table.setItem(row, 0, name_item)

        started = format_display_time(rec.get("started_at"))
        time_item = QTableWidgetItem(started)
        time_item.setToolTip(str(rec.get("started_at") or ""))
        self.table.setItem(row, 1, time_item)

        trig = trigger_text(rec)
        trig_item = QTableWidgetItem(trig)
        trig_item.setToolTip(trig)
        self.table.setItem(row, 2, trig_item)

        status = str(rec.get("status") or "running")
        result_item = QTableWidgetItem(_STATUS_TEXT.get(status, status))
        result_item.setForeground(_status_color(status))
        result_item.setToolTip(str(rec.get("summary") or rec.get("error") or ""))
        self.table.setItem(row, 3, result_item)

        ops = QWidget()
        op_lay = QHBoxLayout(ops)
        op_lay.setContentsMargins(0, 0, 0, 0)
        op_lay.setSpacing(2)
        btn = link_button("查看")
        btn.clicked.connect(lambda _=False, rid=rec.get("id"): self._open_detail(rid))
        op_lay.addWidget(btn)
        op_lay.addStretch(1)
        self.table.setCellWidget(row, 4, ops)

    # ------------------------------------------------------------- 操作
    def _scheduler(self):
        mw = getattr(self, "main_window", None)
        return getattr(mw, "scheduler", None) if mw is not None else None

    def _open_detail(self, record_id: str | None) -> None:
        rec = runtime.runs().get(str(record_id or ""))
        if rec is None:
            return
        RunDetailDialog(rec, self, scheduler=self._scheduler()).exec()

    def _on_double_click(self, row: int, _col: int) -> None:
        if 0 <= row < len(self._rows):
            self._open_detail(self._rows[row].get("id"))

    def _open_error_dialog(self) -> None:
        RunErrorDialog(self, scheduler=self._scheduler()).exec()
        self.refresh_table()

    def _clear_logs(self) -> None:
        total = runtime.runs().stats().get("total", 0)
        if not total:
            self.status_label.setText("当前没有运行日志")
            return
        answer = QMessageBox.question(
            self, "清空运行日志",
            f"确定清空全部 {total} 条运行记录吗？此操作不可恢复（不会影响计划任务本身）。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        removed = runtime.runs().clear()
        self.refresh_table()
        self.status_label.setText(f"已清空 {removed} 条运行记录")

    def on_record(self, _record: dict | None = None) -> None:
        """调度器发出 run_recorded 时调用：实时刷新列表."""
        self.refresh_table()
