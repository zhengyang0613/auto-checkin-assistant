"""百度贴吧签到页（BaiduTiebaPlugin）.

支持内嵌浏览器登录（自动抓取 BDUSS Cookie）或手动输入 BDUSS；
查询 / 签到通过 tieba_api 纯 HTTP 执行（线程中运行，结果经信号切回 GUI 线程）。
"""

from __future__ import annotations

import threading

from ..store import today_text
from . import tieba_api
from .single import BdussInputRow, SinglePageBase


class BaiduTiebaPage(SinglePageBase):
    site_id = "tieba"
    page_title = "百度贴吧签到"
    page_subtitle = "签到所有关注的贴吧"
    info_text = (
        "程序会读取已登录百度账号关注的贴吧列表，只签到今日尚未签到的贴吧；支持内嵌浏览器登录，也可手动输入 BDUSS。"
    )
    login_hint = (
        "请在下方网页中直接输入百度账号密码或扫码登录，程序会自动读取并校验登录状态（下次启动无需重新登录）；"
        "也可改用手动输入 BDUSS。"
    )
    login_label = "登录百度账号"
    query_label = "查询"
    sign_label = "一键签到"
    account_title = "百度账号"
    busy_query_text = "正在查询贴吧签到状态..."
    guide_html = (
        "1. 点击「登录百度账号」，在弹出的网页中直接输入百度账号密码或扫码登录，程序会自动读取并校验登录状态；"
        "也可手动输入 BDUSS 并点击「使用此 BDUSS 登录」。<br>"
        "2. 点击「查询」可查看关注的贴吧数量与今日已签到数量；点击「一键签到」只会签到今日尚未签到的贴吧。<br>"
        "3. 自动执行请在「设置」中开启定时任务或开机自动签到；电脑需开机并联网。<br>"
        "4. 登录凭据属于敏感信息，程序仅在本机保存，请勿泄露。"
    )

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pending_bduss = ""
        self.bduss_row = BdussInputRow()
        self.extra_area.addWidget(self.bduss_row)
        self.bduss_row.button.clicked.connect(self._bduss_login)

    # ------------------------------------------------------------ 手动 BDUSS
    def _bduss_login(self) -> None:
        if self._busy:
            self.set_message("其他任务正在进行，请稍候再试")
            return
        bduss = self.bduss_row.edit.text().strip()
        if not bduss:
            self.set_message("BDUSS 不能为空")
            return
        self._busy = True
        self._pending_key = "bduss"
        self._pending_bduss = bduss
        self.bduss_row.button.setEnabled(False)
        self.refresh_ui()
        self.set_message("正在校验 BDUSS ...")

        def work() -> None:
            self.asyncResult.emit(tieba_api.tieba_verify(bduss))

        threading.Thread(target=work, daemon=True).start()

    def _on_async_result(self, result: dict) -> None:
        if self._pending_key == "bduss":
            self._pending_key = ""
            self._busy = False
            self.bduss_row.button.setEnabled(True)
            if result.get("ok"):
                acc = self.store.ensure_single(self.site)
                acc.update({
                    "logged_in": True,
                    "bduss": self._pending_bduss,
                    "name": result.get("name") or "贴吧账号",
                    "auth_expired": False,
                })
                self.store.save()
                self.bduss_row.edit.clear()
                self.refresh_ui()
                self.set_message("登录校验成功，已保存 BDUSS。")
            else:
                self.refresh_ui()
                self.set_message(str(result.get("message") or "BDUSS 无效或已过期，未能登录贴吧，请检查后重试。"))
            return
        super()._on_async_result(result)

    # ------------------------------------------------------------ 查询 / 签到
    def _execute(self, key: str, acc: dict) -> None:
        bduss = str(acc.get("bduss") or "")
        if not bduss:
            self._finish({"status": "fail", "message": "请先登录百度账号或输入 BDUSS"})
            return

        def work() -> None:
            try:
                if key == "query":
                    res = tieba_api.tieba_query(bduss)
                else:
                    res = tieba_api.tieba_sign(bduss)
                    if res.get("status") == "ok":
                        res.setdefault("last_sign_date", today_text())
                res.setdefault("status", "ok")
                self.asyncResult.emit(res)
            except tieba_api.TiebaAuthError as exc:
                self.asyncResult.emit({"status": "expired", "message": str(exc), "login_expired": True})
            except tieba_api.TiebaError as exc:
                self.asyncResult.emit({"status": "fail", "message": str(exc)})
            except Exception as exc:  # noqa: BLE001
                self.asyncResult.emit({"status": "fail", "message": f"贴吧签到失败：{exc}"})

        threading.Thread(target=work, daemon=True).start()
