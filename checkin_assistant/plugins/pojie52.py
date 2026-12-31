"""吾爱破解签到页（Pojie52Plugin）：每日签到红包任务.

使用重建模板 pojie52.js（MODE=query / sign），在 www.52pojie.cn 已登录页面上下文执行：
  读取 home.php?mod=task 找到签到任务 → do=apply → 核对 home.php?mod=task&item=done 的“完成于”日期。
"""

from __future__ import annotations

import json

from .. import runtime
from ..js_templates import render
from ..store import today_text
from ..web import BrowserTask, BrowserTaskManager
from .single import SinglePageBase


class Pojie52Page(SinglePageBase):
    site_id = "pojie52"
    page_title = "吾爱破解签到"
    page_subtitle = "每日签到红包任务"
    info_text = (
        "程序会在后台通过站点会话自动执行「每日签到红包任务」，通常不会弹出窗口；"
        "若站点要求输入验证码或拖动滑块导致失败，请稍后重试或在网页中手动完成。"
    )
    login_hint = "请在下方网页中登录吾爱破解账号（支持用户名密码、安全提问）。登录成功后程序会自动保存登录状态。"
    login_label = "登录吾爱破解账号"
    query_label = "查询签到状态"
    sign_label = "一键签到"
    account_title = "吾爱破解账号"
    busy_query_text = "正在核对今日签到记录..."
    guide_html = (
        "1. 点击「登录吾爱破解账号」，在弹出的网页中登录吾爱破解账号（支持用户名密码、安全提问）。"
        "登录成功后程序会自动保存登录状态，下次启动无需重新登录。<br>"
        "2. 点击「一键签到」会自动找到「每日签到红包任务」并申请（申请成功即完成签到并领取奖励）；"
        "点击「查询签到状态」可查看今日是否已签到。<br>"
        "3. 若站点要求输入验证码或拖动滑块，程序会提示失败，请稍后重试。<br>"
        "4. 论坛在开放注册等时段可能暂停签到任务，此时会提示失败原因，请稍后重试。<br>"
        "5. 登录凭据属于敏感信息，程序仅在本机保存，请勿泄露。"
    )

    def _execute(self, key: str, acc: dict) -> None:
        expr = render("pojie52.js", key)

        def on_result(ok: bool, text: str) -> None:
            self._finish(self._apply(key, ok, text))

        BrowserTaskManager.instance().submit(BrowserTask(
            self.site, "default", "https://www.52pojie.cn/home.php?mod=task", expr, on_result,
            timeout_ms=runtime.settings().timeout_sec() * 1000, title="吾爱破解签到",
        ))

    def _apply(self, key: str, ok: bool, text: str) -> dict:
        if not ok:
            return {"status": "fail", "message": text or "处理失败"}
        try:
            data = json.loads(text)
        except Exception:
            return {"status": "fail", "message": "返回数据异常，请稍后重试"}
        if data.get("authExpired"):
            return {"status": "expired", "message": "登录已失效，请重新登录", "login_expired": True}
        if data.get("error"):
            return {"status": "fail", "message": str(data.get("error"))}

        done_date = str(data.get("doneDate") or "")
        already = bool(data.get("already"))
        found = bool(data.get("found"))
        action = str(data.get("action") or "none")
        action_msg = str(data.get("actionMsg") or "")

        if key == "query":
            if already:
                detail = "每日签到红包任务已完成" + (f"（完成于 {done_date}）" if done_date else "")
                return {
                    "status": "ok", "message": "查询完成：今日已签到",
                    "headline": "今日已签到", "detail": detail, "today_checked": True,
                }
            if found:
                title = str(data.get("title") or "每日签到")
                return {
                    "status": "ok", "message": "今日未签到，可点击「一键签到」完成每日签到红包任务",
                    "headline": "今日未签到", "detail": f"找到签到任务：{title}",
                    "today_checked": False,
                }
            return {
                "status": "ok", "message": "未找到每日签到任务，论坛可能暂时暂停了签到任务",
                "headline": "未找到签到任务", "detail": "未找到每日签到任务，论坛可能暂时暂停了签到任务",
                "today_checked": False,
            }

        if action == "ok":
            detail = "每日签到红包任务已完成" + (f"（完成于 {done_date}）" if done_date else "")
            return {
                "status": "ok", "message": "吾爱破解签到成功：每日签到红包任务已完成",
                "headline": "今日已签到", "detail": detail, "today_checked": True,
                "last_sign_date": today_text(),
            }
        if action == "already":
            return {
                "status": "already", "message": "今日已签到，无需重复签到",
                "headline": "今日已签到", "detail": "每日签到红包任务已完成" + (f"（完成于 {done_date}）" if done_date else ""),
                "today_checked": True,
            }
        msg = action_msg or "任务尚未完成，请稍后重试"
        if "未找到" in msg:
            message = f"吾爱破解签到失败：{msg}"
        else:
            message = f"吾爱破解签到失败：{msg}"
        return {
            "status": "fail", "message": message,
            "headline": "签到失败", "detail": msg,
        }
