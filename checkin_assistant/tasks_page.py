"""定时任务规划页面（计划任务列表 + 新建/编辑弹窗）."""

from __future__ import annotations

from PySide6.QtCore import Qt, QTime
from PySide6.QtWidgets import (
    QAbstractItemView, QCheckBox, QComboBox, QDialog, QFrame, QGridLayout, QHBoxLayout,
    QHeaderView, QLabel, QLineEdit, QMessageBox, QStackedWidget, QTableWidget,
    QTableWidgetItem, QTimeEdit, QVBoxLayout, QWidget,
)

from . import runtime
from .sites import NAV_ORDER, SITES
from .tasks import (
    WEEKDAY_NAMES, describe_next_run, describe_schedule, describe_schedule_short,
    normalize_schedule,
)
from .widgets import (
    ToggleSwitch, link_button, make_button, make_card, make_label, make_page_header,
    make_section_card,
)


def parse_days_text(text: str) -> list[int]:
    """解析「每月几号」输入：支持 1,15 / 1、15 / 空格分隔；返回排好序的日期列表."""
    raw = str(text or "").replace("，", ",").replace("、", ",").replace(" ", ",")
    days: set[int] = set()
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        if not part.isdigit():
            raise ValueError(f"日期「{part}」不是数字，请输入 1-31")
        day = int(part)
        if not 1 <= day <= 31:
            raise ValueError(f"日期 {day} 超出范围，请输入 1-31")
        days.add(day)
    return sorted(days)


class TaskDialog(QDialog):
    """新建 / 编辑计划任务."""

    def __init__(self, parent: QWidget | None = None, task: dict | None = None):
        super().__init__(parent)
        self._editing = task is not None
        self._task = dict(task) if task else {}
        self._auto_name = ""
        self.setObjectName("formDialog")
        self.setWindowTitle("编辑计划任务" if self._editing else "新建计划任务")
        self.setModal(True)
        self.setFixedWidth(500)

        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 18)
        root.setSpacing(12)

        title = QLabel("编辑计划任务" if self._editing else "新建计划任务")
        title.setObjectName("dialogTitle")
        root.addWidget(title)

        divider = QFrame()
        divider.setObjectName("formDivider")
        divider.setFixedHeight(1)
        root.addWidget(divider)

        form = QGridLayout()
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)
        form.setColumnStretch(1, 1)

        def label(text: str) -> QLabel:
            lbl = QLabel(text)
            lbl.setObjectName("formLabel")
            return lbl

        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("给任务起个名字，例如：WorkBuddy 每日签到")
        form.addWidget(label("任务名称"), 0, 0)
        form.addWidget(self.name_edit, 0, 1)

        self.site_combo = QComboBox()
        self.site_combo.addItem("全部站点（一键签到已登录账号）", "all")
        for site in NAV_ORDER:
            self.site_combo.addItem(SITES[site]["name"], site)
        form.addWidget(label("目标应用"), 1, 0)
        form.addWidget(self.site_combo, 1, 1)

        self.freq_combo = QComboBox()
        self.freq_combo.addItem("每天", "daily")
        self.freq_combo.addItem("每周", "weekly")
        self.freq_combo.addItem("每月", "monthly")
        form.addWidget(label("执行频率"), 2, 0)
        form.addWidget(self.freq_combo, 2, 1)

        self.time_edit = QTimeEdit()
        self.time_edit.setDisplayFormat("HH:mm")
        self.time_edit.setWrapping(True)
        form.addWidget(label("执行时间"), 3, 0)
        form.addWidget(self.time_edit, 3, 1)

        self.repeat_label = label("重复日期")
        self.repeat_box = QWidget()
        rlay = QHBoxLayout(self.repeat_box)
        rlay.setContentsMargins(0, 0, 0, 0)
        rlay.setSpacing(4)
        self.weekday_checks: list[QCheckBox] = []
        for name in WEEKDAY_NAMES:
            chk = QCheckBox(name)
            chk.setChecked(name in WEEKDAY_NAMES[:5])
            chk.toggled.connect(lambda _=False: self._update_preview())
            self.weekday_checks.append(chk)
            rlay.addWidget(chk)
        self.days_edit = QLineEdit()
        self.days_edit.setPlaceholderText("每月几号执行，例如：1 或 1,15")
        self.days_edit.textChanged.connect(lambda _: self._update_preview())
        rlay.addWidget(self.days_edit, 1)
        form.addWidget(self.repeat_label, 4, 0)
        form.addWidget(self.repeat_box, 4, 1)
        root.addLayout(form)

        self.preview = make_label("", "hint")
        root.addWidget(self.preview)

        divider2 = QFrame()
        divider2.setObjectName("formDivider")
        divider2.setFixedHeight(1)
        root.addWidget(divider2)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        btn_row.addStretch(1)
        btn_cancel = make_button("取消")
        btn_cancel.clicked.connect(self.reject)
        btn_save = make_button("保存", primary=True)
        btn_save.setDefault(True)
        btn_save.clicked.connect(self._on_save)
        btn_row.addWidget(btn_cancel)
        btn_row.addWidget(btn_save)
        root.addLayout(btn_row)

        # 填充编辑态初值
        if self._task:
            self.name_edit.setText(str(self._task.get("name") or ""))
            idx = self.site_combo.findData(self._task.get("site") or "all")
            if idx >= 0:
                self.site_combo.setCurrentIndex(idx)
            sched = normalize_schedule(self._task.get("schedule"))
            fidx = self.freq_combo.findData(sched["mode"])
            if fidx >= 0:
                self.freq_combo.setCurrentIndex(fidx)
            hour, minute = sched["time"].split(":")
            self.time_edit.setTime(QTime(int(hour), int(minute)))
            if sched["mode"] == "weekly":
                for chk, day in zip(self.weekday_checks, range(7)):
                    chk.setChecked(day in (sched.get("weekdays") or []))
            elif sched["mode"] == "monthly":
                self.days_edit.setText(",".join(str(d) for d in (sched.get("days") or [1])))

        self.freq_combo.currentIndexChanged.connect(self._on_freq_changed)
        self.site_combo.currentIndexChanged.connect(self._on_site_changed)
        self.time_edit.timeChanged.connect(lambda _: self._update_preview())
        self._on_freq_changed()
        self._maybe_suggest_name()

    # ------------------------------------------------------------- 交互
    def _on_freq_changed(self) -> None:
        mode = self.freq_combo.currentData()
        show_repeat = mode in ("weekly", "monthly")
        self.repeat_label.setVisible(show_repeat)
        self.repeat_box.setVisible(show_repeat)
        weekly = mode == "weekly"
        for chk in self.weekday_checks:
            chk.setVisible(weekly)
        self.days_edit.setVisible(mode == "monthly")
        self._update_preview()

    def _on_site_changed(self) -> None:
        self._maybe_suggest_name()
        self._update_preview()

    def _suggest_name(self) -> str:
        site = self.site_combo.currentData() or "all"
        if site == "all":
            return "一键签到已登录账号"
        return f"{SITES.get(site, {}).get('name', site)}"

    def _maybe_suggest_name(self) -> None:
        current = self.name_edit.text().strip()
        if current and current != self._auto_name:
            return  # 用户自己改过名字，不再覆盖
        self._auto_name = self._suggest_name()
        self.name_edit.setText(self._auto_name)

    def _current_schedule(self) -> dict:
        mode = self.freq_combo.currentData() or "daily"
        raw: dict = {"mode": mode, "time": self.time_edit.time().toString("HH:mm")}
        if mode == "weekly":
            raw["weekdays"] = [i for i, chk in enumerate(self.weekday_checks) if chk.isChecked()]
        elif mode == "monthly":
            try:
                raw["days"] = parse_days_text(self.days_edit.text()) or [1]
            except ValueError:
                raw["days"] = [1]
        return normalize_schedule(raw)

    def _update_preview(self) -> None:
        sched = self._current_schedule()
        text = f"执行条件：{describe_schedule(sched)}"
        nxt = describe_next_run(sched)
        if nxt:
            text += f"　·　下次执行：{nxt}"
        self.preview.setText(text)

    def _on_save(self) -> None:
        mode = self.freq_combo.currentData() or "daily"
        if mode == "weekly" and not any(c.isChecked() for c in self.weekday_checks):
            QMessageBox.warning(self, "请选择日期", "「每周」模式请至少选择一天。")
            return
        if mode == "monthly":
            try:
                days = parse_days_text(self.days_edit.text())
            except ValueError as exc:
                QMessageBox.warning(self, "日期格式有误", str(exc))
                return
            if not days:
                QMessageBox.warning(self, "请填写日期", "「每月」模式请填写每月几号执行，例如 1 或 1,15。")
                return
        self.accept()

    # ------------------------------------------------------------- 输出
    def result_task(self) -> dict:
        site = self.site_combo.currentData() or "all"
        name = self.name_edit.text().strip()
        if not name:
            name = "一键签到已登录账号" if site == "all" else str(SITES.get(site, {}).get("name") or site)
        schedule = self._current_schedule()
        if schedule["mode"] == "monthly":
            try:
                schedule["days"] = parse_days_text(self.days_edit.text()) or [1]
            except ValueError:
                schedule["days"] = [1]
        result = {"name": name, "site": site, "schedule": schedule}
        if self._editing and self._task.get("id"):
            result["id"] = self._task["id"]
        return result


class TasksPage(QWidget):
    """左侧导航「定时任务」页面."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.main_window = None
        self._rows: list[dict] = []
        self._build_ui()
        self.refresh()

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
            "定时任务",
            "规划每天 / 每周 / 每月自动执行的签到任务，可随时启停或手动立即运行；执行结果在「运行日志」页查看",
        ))
        outer.addWidget(body)

        card, lay = make_card()
        lay.setSpacing(12)

        # 工具栏：左侧计数，右侧搜索 / 筛选 / 新建
        bar = QHBoxLayout()
        bar.setSpacing(8)
        self.title_label = QLabel("计划任务")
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
        self.filter_combo.setMinimumWidth(100)
        self.filter_combo.addItem("全部", "all")
        self.filter_combo.addItem("已启用", "enabled")
        self.filter_combo.addItem("已停用", "disabled")
        self.filter_combo.currentIndexChanged.connect(lambda _: self.refresh_table())
        bar.addWidget(self.filter_combo)

        self.btn_new = make_button("＋ 新建任务", primary=True)
        self.btn_new.clicked.connect(self._new_task)
        bar.addWidget(self.btn_new)
        lay.addLayout(bar)

        # 表格 / 空状态
        self.stack = QStackedWidget()
        self.table = QTableWidget(0, 6)
        self.table.setHorizontalHeaderLabels(["名称", "类型", "应用", "执行条件", "启用", "操作"])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(46)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.NoSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.table.setShowGrid(False)
        header = self.table.horizontalHeader()
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        header.setStretchLastSection(False)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(1, 70)
        header.setSectionResizeMode(2, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(2, 190)
        header.setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(4, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(4, 70)
        header.setSectionResizeMode(5, QHeaderView.ResizeMode.Fixed)
        self.table.setColumnWidth(5, 168)
        self.stack.addWidget(self.table)

        empty = QWidget()
        empty_layout = QVBoxLayout(empty)
        empty_layout.addStretch(1)
        empty_title = make_label("还没有定时任务", "emptyHint")
        empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_sub = make_label("点击右上角「＋ 新建任务」添加：每天 / 每周 / 每月到点自动签到", "emptyHint")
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
        lay.addWidget(make_label(
            "同一时间只执行一个任务；错过的时间点不补跑；失败的账号按「设置 → 失败自动重试」每 30 分钟重试一次。"
            "修改后即时生效，无需重启。",
            "hint",
        ))
        root.addWidget(card, 1)

    # ------------------------------------------------------------- 数据
    def on_shown(self) -> None:
        self.refresh_table()

    def refresh(self) -> None:
        self.refresh_table()

    def refresh_table(self) -> None:
        store = runtime.tasks()
        tasks = store.all()
        total, enabled = store.count()
        self.count_label.setText(f"共 {total} 个 · 启用 {enabled} 个")
        self.title_label.setText(f"计划任务 {total}")

        keyword = self.search_edit.text().strip().lower()
        mode = self.filter_combo.currentData() or "all"
        rows: list[dict] = []
        for task in tasks:
            if mode == "enabled" and not task.get("enabled"):
                continue
            if mode == "disabled" and task.get("enabled"):
                continue
            if keyword:
                hay = f"{task.get('name', '')} {SITES.get(task.get('site'), {}).get('name', '')}".lower()
                if keyword not in hay:
                    continue
            rows.append(task)
        self._rows = rows
        self.table.setRowCount(0)
        self.table.setRowCount(len(rows))
        for row, task in enumerate(rows):
            self._fill_row(row, task)
        self.stack.setCurrentIndex(0 if rows else 1)
        if not rows and total == 0:
            self.empty_sub.setText("点击右上角「＋ 新建任务」添加：每天 / 每周 / 每月到点自动签到")
        elif not rows:
            self.empty_sub.setText("没有符合筛选条件的任务，试试清空搜索或切换筛选")

    def _fill_row(self, row: int, task: dict) -> None:
        site = str(task.get("site") or "all")
        name_item = QTableWidgetItem(str(task.get("name") or ""))
        last_run = str(task.get("last_run_at") or "")
        last_status = str(task.get("last_status") or "")
        if last_run:
            status_txt = {"ok": "成功", "fail": "失败", "running": "运行中"}.get(last_status, last_status or "—")
            name_item.setToolTip(f"最近执行：{last_run}（{status_txt}）")
        self.table.setItem(row, 0, name_item)

        type_item = QTableWidgetItem("定时")
        type_item.setForeground(Qt.GlobalColor.gray)
        self.table.setItem(row, 1, type_item)

        app_text = "全部站点（一键签到）" if site == "all" else str(SITES.get(site, {}).get("name") or site)
        app_item = QTableWidgetItem(app_text)
        app_item.setToolTip(app_text)
        self.table.setItem(row, 2, app_item)

        schedule = task.get("schedule") or {}
        cond_item = QTableWidgetItem(describe_schedule_short(schedule))
        nxt = describe_next_run(schedule)
        cond_item.setToolTip(f"{describe_schedule(schedule)}\n下次执行：{nxt}" if nxt else describe_schedule(schedule))
        self.table.setItem(row, 3, cond_item)

        toggle = ToggleSwitch()
        toggle.setChecked(bool(task.get("enabled")))
        toggle.setToolTip("启用 / 停用该任务")
        toggle.toggled.connect(lambda checked, tid=task["id"]: self._toggle_task(tid, checked))
        wrap = QWidget()
        wlay = QHBoxLayout(wrap)
        wlay.setContentsMargins(0, 0, 0, 0)
        wlay.addWidget(toggle)
        wlay.addStretch(1)
        self.table.setCellWidget(row, 4, wrap)

        ops = QWidget()
        op_lay = QHBoxLayout(ops)
        op_lay.setContentsMargins(0, 0, 0, 0)
        op_lay.setSpacing(2)
        for text, slot, danger in (
            ("运行", self._run_task, False),
            ("编辑", self._edit_task, False),
            ("删除", self._delete_task, True),
        ):
            btn = link_button(text, danger=danger)
            btn.clicked.connect(lambda _=False, tid=task["id"], fn=slot: fn(tid))
            op_lay.addWidget(btn)
        op_lay.addStretch(1)
        self.table.setCellWidget(row, 5, ops)

    # ------------------------------------------------------------- 操作
    def _find_task(self, task_id: str) -> dict | None:
        return runtime.tasks().get(task_id)

    def _new_task(self) -> None:
        dialog = TaskDialog(self)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            data = dialog.result_task()
            task = runtime.tasks().add(data["name"], data["site"], data["schedule"], True)
            self.refresh_table()
            self.status_label.setText(f"已创建计划任务「{task['name']}」：{describe_schedule(task['schedule'])}")

    def _edit_task(self, task_id: str) -> None:
        task = self._find_task(task_id)
        if task is None:
            return
        dialog = TaskDialog(self, task)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            data = dialog.result_task()
            runtime.tasks().update(task_id, name=data["name"], site=data["site"], schedule=data["schedule"])
            self.refresh_table()
            self.status_label.setText(f"已保存计划任务「{data['name']}」：{describe_schedule(data['schedule'])}")

    def _toggle_task(self, task_id: str, checked: bool) -> None:
        runtime.tasks().set_enabled(task_id, checked)
        task = self._find_task(task_id)
        name = str((task or {}).get("name") or "")
        self.refresh_table()
        self.status_label.setText(f"已{'启用' if checked else '停用'}任务「{name}」")

    def _delete_task(self, task_id: str) -> None:
        task = self._find_task(task_id)
        if task is None:
            return
        answer = QMessageBox.question(
            self, "删除计划任务",
            f"确定删除计划任务「{task.get('name', '')}」吗？\n删除后不再自动执行，已有的运行日志会保留。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if answer != QMessageBox.StandardButton.Yes:
            return
        runtime.tasks().delete(task_id)
        self.refresh_table()
        self.status_label.setText(f"已删除计划任务「{task.get('name', '')}」")

    def _run_task(self, task_id: str) -> None:
        task = self._find_task(task_id)
        if task is None:
            return
        mw = getattr(self, "main_window", None)
        scheduler = getattr(mw, "scheduler", None) if mw is not None else None
        if scheduler is None:
            self.status_label.setText("调度器尚未就绪，无法运行任务")
            return
        started, msg = scheduler.run_task(task, trigger="manual")
        if started:
            self.status_label.setText(f"已开始运行「{task['name']}」，执行进度与结果见「运行日志」页")
        else:
            self.status_label.setText(f"未能运行「{task['name']}」：{msg}")
            QMessageBox.information(self, "无法运行任务", msg)
