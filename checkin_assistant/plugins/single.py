"""单账号站点页面基类（CheckinTab 复刻）：账号卡 + 状态卡 + 使用说明卡."""

from __future__ import annotations

import time

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QLineEdit, QVBoxLayout, QWidget,
)

from .. import runtime
from ..sites import SITES
from ..store import now_text, today_text
from ..web import WebLoginDialog, clear_profile
from ..widgets import make_button, make_card, make_label, make_page_header
from .base import SitePage

_ACC_UPDATE_KEYS = (
    "name", "phone", "headline", "detail", "today_checked", "last_sign_date",
    "streak", "reward", "travel",
)


class SinglePageBase(SitePage):
    site_id: str = ""
    page_title: str = ""
    page_subtitle: str = ""
    info_text: str = ""
    guide_html: str = ""
    login_hint: str = ""
    login_label: str = "登录账号"
    query_label: str = "查询状态"
    sign_label: str = "一键签到"
    account_title: str = "账号"
    busy_query_text: str = "正在查询签到状态..."

    # 异步结果桥（子类在后台线程里 emit）
    asyncResult = Signal(dict)

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.site = self.site_id
        self.store = runtime.accounts()
        self._auto_queried = False
        self._pending_key = ""
        self._build_ui()
        self.asyncResult.connect(self._on_async_result)
        self.refresh_ui()

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(24, 20, 24, 20)
        root.setSpacing(14)

        root.addWidget(make_page_header(self.page_title, self.page_subtitle))
        if self.info_text:
            root.addWidget(make_label(self.info_text, "infoStrip"))

        # 账号卡
        card, lay = make_card()
        sec = QLabel(self.account_title)
        sec.setObjectName("sectionTitle")
        lay.addWidget(sec)

        row = QHBoxLayout()
        row.setSpacing(10)
        self.account_label = QLabel("未登录")
        self.account_label.setStyleSheet("font-size:16px;font-weight:600;color:#1F2937;")
        self.badge = QLabel("未登录")
        self.badge.setObjectName("statBadge")
        row.addWidget(self.account_label)
        row.addStretch(1)
        row.addWidget(self.badge)
        lay.addLayout(row)

        btns = QHBoxLayout()
        btns.setSpacing(8)
        self.buttons: dict[str, object] = {}
        self.buttons["login"] = make_button(self.login_label, primary=True)
        self.buttons["query"] = make_button(self.query_label)
        self.buttons["sign"] = make_button(self.sign_label, primary=True)
        self.buttons["logout"] = make_button("退出账号", danger=True)
        for key in ("login", "query", "sign", "logout"):
            self.buttons[key].clicked.connect(lambda checked=False, k=key: self.run_command(k))
            btns.addWidget(self.buttons[key])
        btns.addStretch(1)
        lay.addLayout(btns)
        root.addWidget(card)

        # 状态卡
        card2, lay2 = make_card()
        st = QLabel("签到状态")
        st.setObjectName("sectionTitle")
        lay2.addWidget(st)
        self.headline = QLabel("尚未查询")
        self.headline.setStyleSheet("font-size:16px;font-weight:600;color:#1F2937;")
        self.headline.setWordWrap(True)
        self.detail = make_label("登录后即可查询或签到", "statusText")
        lay2.addWidget(self.headline)
        lay2.addWidget(self.detail)
        root.addWidget(card2)

        # 额外区域（贴吧用来放 BDUSS 输入框）
        self.extra_area = QVBoxLayout()
        self.extra_area.setContentsMargins(0, 0, 0, 0)
        root.addLayout(self.extra_area)

        # 使用说明卡
        if self.guide_html:
            card3, lay3 = make_card()
            gt = QLabel("使用说明")
            gt.setObjectName("sectionTitle")
            lay3.addWidget(gt)
            guide = QLabel(self.guide_html)
            guide.setTextFormat(Qt.TextFormat.RichText)
            guide.setWordWrap(True)
            guide.setObjectName("hint")
            guide.setStyleSheet("color:#5B6475;")
            lay3.addWidget(guide)
            root.addWidget(card3)

        self.message_label = QLabel("")
        self.message_label.setObjectName("statusText")
        self.message_label.setWordWrap(True)
        root.addWidget(self.message_label)
        root.addStretch(1)

    # ------------------------------------------------------------- 界面刷新
    def refresh_ui(self) -> None:
        acc = self.store.ensure_single(self.site)
        logged = bool(acc.get("logged_in")) and not acc.get("auth_expired")
        name = str(acc.get("name") or acc.get("phone") or "")
        self.account_label.setText(name if logged else ("登录已失效" if acc.get("auth_expired") else "未登录"))
        if logged:
            self.badge.setText("会话有效")
        elif acc.get("auth_expired"):
            self.badge.setText("登录失效")
        else:
            self.badge.setText("未登录")
        self.buttons["login"].setVisible(not logged)
        self.buttons["logout"].setVisible(bool(acc.get("logged_in")))
        self.buttons["query"].setEnabled(logged and not self._busy)
        self.buttons["sign"].setEnabled(logged and not self._busy)
        self.buttons["login"].setEnabled(not self._busy)
        self.buttons["logout"].setEnabled(not self._busy)
        if not logged:
            self.headline.setText("尚未查询")
            self.detail.setText("登录后即可查询或签到")
        else:
            self.headline.setText(str(acc.get("headline") or "会话有效"))
            self.detail.setText(str(acc.get("detail") or "点击「%s」查看今日签到情况" % self.query_label))

    def set_message(self, text: str) -> None:
        self.message_label.setText(text)

    # ------------------------------------------------------------- 命令入口
    def run_command(self, key: str, on_finished=None) -> None:
        if self._busy:
            self.set_message("其他任务正在进行，请稍候再试")
            return
        if key == "login":
            self._login()
            return
        if key == "logout":
            self._logout()
            return
        acc = self.store.ensure_single(self.site)
        if not acc.get("logged_in") or acc.get("auth_expired"):
            self.set_message("请先登录后重试")
            return
        self._busy = True
        self._pending_key = key
        self._pending_finished = on_finished
        self.refresh_ui()
        self.set_message(self.busy_query_text if key == "query" else f"正在{self.sign_label}...")
        self._execute(key, acc)

    def _execute(self, key: str, acc: dict) -> None:  # pragma: no cover - 子类实现
        self._finish({"status": "fail", "message": "未实现"})

    def _finish(self, result: dict) -> None:
        self._busy = False
        acc = self.store.ensure_single(self.site)
        for key in _ACC_UPDATE_KEYS:
            if key in result:
                acc[key] = result[key]
        status = str(result.get("status") or "fail")
        if result.get("login_expired") or status == "expired":
            acc["auth_expired"] = True
            acc["logged_in"] = True
        acc["last_refresh"] = now_text()
        settings = runtime.settings()
        if status in ("fail", "expired") and settings.get_bool("auto_retry"):
            acc["retry_count"] = int(acc.get("retry_count") or 0) + 1
            acc["next_retry_at_ms"] = int((time.time() + 1800) * 1000)
        else:
            acc["retry_count"] = 0
            acc["next_retry_at_ms"] = 0
        self.store.save()
        self.refresh_ui()
        message = str(result.get("message") or "")
        self.set_message(message)
        if status == "expired":
            self.loginExpired.emit(f"{self.page_title}：登录状态已失效，请重新登录后再试。")
        cb = getattr(self, "_pending_finished", None)
        if cb is not None:
            self._pending_finished = None
            try:
                cb(message)
            except Exception:
                pass

    def _on_async_result(self, result: dict) -> None:
        self._finish(result)

    # ------------------------------------------------------------- 登录/退出
    def _login(self) -> None:
        acc = self.store.ensure_single(self.site)
        dialog = WebLoginDialog(self.site, "default", self, hint=self.login_hint)
        if dialog.exec() == QDialog.DialogCode.Accepted and dialog.result_data:
            data = dict(dialog.result_data)
            data["id"] = "default"
            data["added_at"] = acc.get("added_at") or now_text()
            data["auth_expired"] = False
            self.store.upsert(self.site, data)
            self.refresh_ui()
            self.set_message("登录成功，正在保存登录状态...")
        else:
            clear_profile(self.site, "default", delete_dir=False)

    def _logout(self) -> None:
        acc = self.store.ensure_single(self.site)
        clear_profile(self.site, "default", delete_dir=True)
        try:
            runtime.vault().drop(self.site, "default")
        except Exception:
            pass
        for key in list(acc.keys()):
            if key in ("id", "added_at"):
                continue
            acc.pop(key, None)
        acc["logged_in"] = False
        self.store.save()
        self.refresh_ui()
        self.set_message("已退出账号（下次登录时会清除浏览器中的旧登录状态）")

    # ------------------------------------------------------------- 定时/重试
    def retry_due(self) -> None:
        if self._busy:
            return
        if not runtime.settings().get_bool("auto_retry"):
            return
        acc = self.store.ensure_single(self.site)
        due = acc.get("next_retry_at_ms") and int(acc["next_retry_at_ms"]) <= int(time.time() * 1000)
        if due and acc.get("logged_in") and not acc.get("auth_expired"):
            self.run_command(self.default_command())

    def auto_run(self) -> None:
        if self._busy:
            return
        acc = self.store.ensure_single(self.site)
        if acc.get("logged_in") and not acc.get("auth_expired"):
            self.run_command(self.auto_command())

    def on_shown(self) -> None:
        if self._auto_queried:
            return
        if not runtime.settings().get_bool("auto_query_on_open"):
            return
        self._auto_queried = True
        acc = self.store.ensure_single(self.site)
        if acc.get("logged_in") and not acc.get("auth_expired"):
            self.run_command("query")

    def default_command(self) -> str:
        return "sign"

    def auto_command(self) -> str:
        return "sign"


class BdussInputRow(QWidget):
    """贴吧页面的手动 BDUSS 输入行。"""

    def __init__(self, placeholder: str = "手动输入 BDUSS（可选）", button_text: str = "使用此 BDUSS 登录", parent=None):
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        self.edit = QLineEdit()
        self.edit.setPlaceholderText(placeholder)
        self.edit.setEchoMode(QLineEdit.EchoMode.Password)
        self.button = make_button(button_text)
        layout.addWidget(self.edit, 1)
        layout.addWidget(self.button)
