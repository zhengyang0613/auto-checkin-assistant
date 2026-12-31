"""多账号签到页通用实现（WorkBuddy / 豆包 / Trae CN 共用）.

对应原程序的 WorkBuddyAccountsTab / MultiAccountTab：
  - 账号表格 + 添加账号（内嵌浏览器登录，自动保存）+ 重新登录 + 移除账号
  - 按命令（刷新 / 签到 / 派猫猫旅行 / 领成长奖励 / 自动任务）对每个账号串行执行 JS 模板
  - 失败账号 30 分钟后自动重试；登录失效时发出 loginExpired 信号
"""

from __future__ import annotations

import json
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import (
    QAbstractItemView, QDialog, QHBoxLayout, QHeaderView, QLabel, QStackedWidget,
    QTableWidget, QTableWidgetItem, QVBoxLayout, QWidget,
)

from .. import runtime
from ..js_templates import render
from ..sites import SITES
from ..store import new_account_id, now_text, today_text
from ..web import BrowserTask, BrowserTaskManager, WebLoginDialog, clear_profile
from ..widgets import make_button, make_card, make_label, make_page_header
from .base import SitePage


class MultiAccountPage(SitePage):
    # -- 子类配置 -------------------------------------------------------------
    site_id: str = ""
    js_template: str = ""
    page_title: str = ""
    page_subtitle: str = ""
    info_text: str = ""
    add_label: str = "添加账号"
    add_hint: str = ""
    columns: list[tuple[str, str]] = []
    stretch_cols: tuple[int, ...] = (0, 3)
    tooltip_cols: tuple[int, ...] = ()
    commands: list[dict] = []
    auto_mode: str = "sign"
    default_mode: str = "sign"

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.site = self.site_id
        self.store = runtime.accounts()
        self._row_ids: list[str] = []
        self._selected_id: str | None = None
        self._refreshing = False
        self._auto_queried = False
        self._build_ui()
        self.refresh_table()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        root.addWidget(make_page_header(self.page_title, self.page_subtitle))
        if self.info_text:
            root.addWidget(make_label(self.info_text, "infoStrip"))

        card, lay = make_card()

        head = QHBoxLayout()
        sec = QLabel("账号列表")
        sec.setObjectName("sectionTitle")
        head.addWidget(sec)
        head.addStretch(1)
        lay.addLayout(head)

        toolbar = QHBoxLayout()
        toolbar.setSpacing(8)
        self.buttons: dict[str, object] = {}

        entries = [{"key": "add", "label": self.add_label, "primary": True}]
        entries.extend(self.commands)
        entries.append({"key": "relogin", "label": "重新登录"})
        entries.append({"key": "remove", "label": "移除账号", "danger": True})
        for entry in entries:
            btn = make_button(entry["label"], primary=bool(entry.get("primary")), danger=bool(entry.get("danger")))
            btn.clicked.connect(lambda checked=False, k=entry["key"]: self.run_command(k))
            toolbar.addWidget(btn)
            self.buttons[entry["key"]] = btn
        toolbar.addStretch(1)
        lay.addLayout(toolbar)

        self.stack = QStackedWidget()

        self.table = QTableWidget(0, len(self.columns))
        self.table.setHorizontalHeaderLabels([c[1] for c in self.columns])
        self.table.verticalHeader().setVisible(False)
        self.table.verticalHeader().setDefaultSectionSize(40)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setShowGrid(False)
        self.table.setAlternatingRowColors(False)
        self.table.itemSelectionChanged.connect(self._on_selection_changed)
        header = self.table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
        for col in range(len(self.columns)):
            if col in self.stretch_cols:
                header.setSectionResizeMode(col, QHeaderView.ResizeMode.Stretch)
            else:
                header.setSectionResizeMode(col, QHeaderView.ResizeMode.ResizeToContents)
        self.stack.addWidget(self.table)

        empty = QWidget()
        empty_layout = QVBoxLayout(empty)
        empty_layout.addStretch(1)
        empty_title = make_label("还没有账号，请先点击「添加账号」", "emptyHint")
        empty_title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_sub = make_label("可调整搜索条件或点击上方按钮添加账号", "emptyHint")
        empty_sub.setAlignment(Qt.AlignmentFlag.AlignCenter)
        empty_layout.addWidget(empty_title)
        empty_layout.addWidget(empty_sub)
        empty_layout.addStretch(1)
        self.stack.addWidget(empty)

        self.stack.setMinimumHeight(300)
        lay.addWidget(self.stack, 1)

        self.status_label = QLabel("")
        self.status_label.setObjectName("statusText")
        self.status_label.setWordWrap(True)
        lay.addWidget(self.status_label)

        root.addWidget(card, 1)

    # ------------------------------------------------------------- 表格刷新
    def row_values(self, acc: dict) -> list[str]:  # pragma: no cover - 子类实现
        return [str(acc.get("name") or "")] + [""] * (len(self.columns) - 1)

    def refresh_table(self) -> None:
        accounts = self.store.accounts(self.site)
        self._refreshing = True
        self.table.clearContents()
        self.table.setRowCount(len(accounts))
        self._row_ids = []
        for row, acc in enumerate(accounts):
            self._row_ids.append(str(acc.get("id", "")))
            values = self.row_values(acc)
            for col in range(len(self.columns)):
                text = str(values[col]) if col < len(values) else ""
                item = QTableWidgetItem(text)
                item.setData(Qt.ItemDataRole.UserRole, acc.get("id"))
                if col in self.tooltip_cols:
                    item.setToolTip(text)
                self.table.setItem(row, col, item)
        self.stack.setCurrentIndex(1 if not accounts else 0)
        if self._selected_id and self._selected_id in self._row_ids:
            self.table.selectRow(self._row_ids.index(self._selected_id))
        self._refreshing = False

    def _on_selection_changed(self) -> None:
        if self._refreshing:
            return
        row = self.table.currentRow()
        if 0 <= row < len(self._row_ids):
            self._selected_id = self._row_ids[row]

    def selected_account(self) -> dict | None:
        row = self.table.currentRow()
        if 0 <= row < len(self._row_ids):
            return self.store.get(self.site, self._row_ids[row])
        return None

    def set_status(self, text: str) -> None:
        self.status_label.setText(text)

    def _update_buttons(self) -> None:
        for btn in self.buttons.values():
            btn.setEnabled(not self._busy)

    # --------------------------------------------------------------- 命令入口
    def run_command(self, key: str, on_finished=None) -> None:
        if key == "add":
            self.add_account()
            return
        if self._busy:
            self.set_status("其他任务正在进行，请稍候再试")
            return
        if key == "relogin":
            self.relogin_selected()
            return
        if key == "remove":
            self.remove_selected()
            return
        cmd = next((c for c in self.commands if c["key"] == key), None)
        if cmd is None:
            return
        accounts = [
            a for a in self.store.accounts(self.site)
            if a.get("logged_in") and not a.get("auth_expired")
        ]
        if not accounts:
            self.set_status("没有已登录账号，请先登录后签到")
            return
        self._run_for(accounts, cmd["mode"], on_finished)

    def _run_for(self, accounts: list[dict], mode: str, on_finished=None) -> None:
        if self._busy:
            return
        self._busy = True
        self._update_buttons()
        results: list[dict] = []
        total = len(accounts)

        def finish() -> None:
            self._busy = False
            self.store.save()
            self.refresh_table()
            self._update_buttons()
            summary = self.summarize(mode, results)
            self.set_status(summary)
            if on_finished is not None:
                try:
                    on_finished(summary)
                except Exception:
                    pass

        def step(index: int) -> None:
            if index >= total:
                finish()
                return
            acc = accounts[index]
            label = acc.get("name") or acc.get("phone") or f"账号 {index + 1}"
            self.set_status(f"正在处理 {label}（{index + 1}/{total}）...")
            expr = render(self.js_template, mode)

            def on_result(ok: bool, text: str) -> None:
                res = self.handle_response(acc, mode, ok, text)
                results.append({
                    "acc": acc,
                    "status": res.get("status", "fail"),
                    "message": res.get("message", ""),
                    "facts": res.get("facts", {}),
                })
                self._schedule_retry(acc, res.get("status", "fail"))
                self.store.save()
                self.refresh_table()
                if res.get("login_expired"):
                    self.loginExpired.emit(f"{label}：登录状态已失效，请重新登录后再试。")
                QTimer.singleShot(0, lambda: step(index + 1))

            task = BrowserTask(
                self.site, acc.get("id"), self.task_url(), expr, on_result,
                timeout_ms=self.timeout_ms(), title=f"{self.page_title} - {label}",
            )
            BrowserTaskManager.instance().submit(task)

        step(0)

    def task_url(self) -> str:
        return SITES[self.site]["home"]

    def timeout_ms(self) -> int:
        return runtime.settings().timeout_sec() * 1000

    def handle_response(self, acc: dict, mode: str, ok: bool, text: str) -> dict:
        if not ok:
            msg = text or "处理失败"
            acc["status_text"] = msg
            return {"status": "fail", "message": msg, "facts": {}}
        try:
            data = json.loads(text)
        except Exception:
            acc["status_text"] = "返回数据异常，请稍后重试"
            return {"status": "fail", "message": "返回数据异常，请稍后重试", "facts": {}}
        return self.apply_result(acc, mode, data)

    def apply_result(self, acc: dict, mode: str, data: dict) -> dict:  # pragma: no cover - 子类实现
        return {"status": "fail", "message": "未实现", "facts": {}}

    def summarize(self, mode: str, results: list[dict]) -> str:
        ok_count = sum(1 for r in results if r["status"] == "ok")
        already = sum(1 for r in results if r["status"] == "already")
        fail = sum(1 for r in results if r["status"] in ("fail", "expired"))
        return f"签到完成：成功 {ok_count} / 已签 {already} / 失败 {fail}"

    def _schedule_retry(self, acc: dict, status: str) -> None:
        if status in ("fail", "expired") and runtime.settings().get_bool("auto_retry"):
            acc["retry_count"] = int(acc.get("retry_count") or 0) + 1
            acc["next_retry_at_ms"] = int((time.time() + 1800) * 1000)
        else:
            acc["retry_count"] = 0
            acc["next_retry_at_ms"] = 0

    # --------------------------------------------------------------- 账号管理
    def add_account(self) -> None:
        if self._busy:
            self.set_status("其他任务正在进行，请稍候再试")
            return
        acc_id = new_account_id()
        dialog = WebLoginDialog(self.site, acc_id, self, hint=self.add_hint)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.result_data:
            data = dict(dialog.result_data)
            data["id"] = acc_id
            data.setdefault("added_at", now_text())
            self.store.upsert(self.site, data)
            self._selected_id = acc_id
            self.refresh_table()
            self.set_status(f"已添加账号：{data.get('name') or data.get('phone') or acc_id}")
        else:
            clear_profile(self.site, acc_id, delete_dir=True)

    def relogin_selected(self) -> None:
        acc = self.selected_account()
        if not acc:
            self.set_status("请先在表格中选择要重新登录的账号")
            return
        dialog = WebLoginDialog(self.site, acc["id"], self, hint=self.add_hint)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.result_data:
            data = dict(dialog.result_data)
            data["id"] = acc["id"]
            data["added_at"] = acc.get("added_at") or now_text()
            data["auth_expired"] = False
            self.store.upsert(self.site, data)
            self.refresh_table()
            self.set_status(f"重新登录成功：{data.get('name') or acc.get('name') or acc['id']}")

    def remove_selected(self) -> None:
        acc = self.selected_account()
        if not acc:
            self.set_status("请先在表格中选择要移除的账号")
            return
        label = acc.get("name") or acc.get("phone") or acc["id"]
        self.store.remove(self.site, acc["id"])
        clear_profile(self.site, acc["id"], delete_dir=True)
        try:
            runtime.vault().drop(self.site, acc["id"])
        except Exception:
            pass
        if self._selected_id == acc["id"]:
            self._selected_id = None
        self.refresh_table()
        self.set_status(f"已移除账号：{label}")

    # --------------------------------------------------------------- 定时相关
    def retry_due(self) -> None:
        if self._busy:
            return
        if not runtime.settings().get_bool("auto_retry"):
            return
        now_ms = int(time.time() * 1000)
        due = [
            a for a in self.store.accounts(self.site)
            if a.get("next_retry_at_ms") and int(a["next_retry_at_ms"]) <= now_ms
            and a.get("logged_in") and not a.get("auth_expired")
        ]
        if not due:
            return
        self._run_for(due[:1], self.default_mode)

    def auto_run(self) -> None:
        if self._busy:
            return
        accounts = [
            a for a in self.store.accounts(self.site)
            if a.get("logged_in") and not a.get("auth_expired")
        ]
        if not accounts:
            return
        self._run_for(accounts, self.auto_mode)

    def on_shown(self) -> None:
        if self._auto_queried:
            return
        if not runtime.settings().get_bool("auto_query_on_open"):
            return
        self._auto_queried = True
        if any(a.get("logged_in") for a in self.store.accounts(self.site)):
            if any(c["key"] == "refresh" for c in self.commands):
                self.run_command("refresh")

    def default_command(self) -> str:
        return self.default_mode

    def auto_command(self) -> str:
        return self.auto_mode


def stamp_today() -> str:
    return today_text()
