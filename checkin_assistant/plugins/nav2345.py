"""2345 每日签到页（Navigator2345Plugin）.

站点：https://jifen.2345.com/ （与 2345 账号通用）。
说明：原程序的签到接口细节未在内嵌 JS 中（在 C++ 插件里），本页使用重建模板 nav2345.js，
      通过页面 DOM 读取签到状态并点击签到按钮，属于尽力还原实现。
"""

from __future__ import annotations

import json

from .. import runtime
from ..js_templates import render
from ..store import today_text
from ..web import BrowserTask, BrowserTaskManager
from .single import SinglePageBase


class Nav2345Page(SinglePageBase):
    site_id = "nav2345"
    page_title = "2345 每日签到"
    page_subtitle = "每天自动领取 2345 每日签到经验"
    info_text = (
        "登录 2345 账号后，程序会打开 jifen.2345.com 读取今日签到状态并领取当日经验"
        "（+5 经验，连续签到还有额外奖励）。"
    )
    login_hint = (
        "请在下方网页中登录 2345 账号（支持手机号验证码、密码）。2345 的每日签到位于 jifen.2345.com，"
        "使用同一个 2345 账号即可登录；登录成功后程序会自动保存登录状态。"
    )
    login_label = "登录 2345 账号"
    query_label = "查询状态"
    sign_label = "一键签到"
    account_title = "2345 账号"
    busy_query_text = "正在查询 2345 签到状态..."
    guide_html = (
        "1. 点击「登录 2345 账号」，在弹出的网页中登录 2345 账号（手机号验证码或密码）。"
        "2345 的每日签到位于 jifen.2345.com，与 2345 账号通用；若尚未开通联盟，请按页面提示免费开通后再登录。<br>"
        "2. 点击「查询状态」可查看今日是否已签到及连续签到天数；点击「一键签到」即可领取当日经验。<br>"
        "3. 登录凭据属于敏感信息，程序仅在本机保存，请勿泄露。"
    )

    def _execute(self, key: str, acc: dict) -> None:
        expr = render("nav2345.js", key)

        def on_result(ok: bool, text: str) -> None:
            self._finish(self._apply(key, ok, text))

        BrowserTaskManager.instance().submit(BrowserTask(
            self.site, "default", "https://jifen.2345.com/", expr, on_result,
            timeout_ms=runtime.settings().timeout_sec() * 1000, title="2345 每日签到",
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

        checked = bool(data.get("checked"))
        streak = int(data.get("streak") or 0)
        action = str(data.get("action") or "none")
        action_msg = str(data.get("actionMsg") or "")
        streak_txt = f"（已连续签到 {streak} 天）" if streak > 0 else ""

        if key == "query":
            if checked:
                return {
                    "status": "ok",
                    "message": f"今日已签到{streak_txt}，无需重复签到",
                    "headline": f"今日已签到{(' ' + str(streak) + ' 天') if streak else ''}",
                    "detail": f"今日已签到，无需重复签到{streak_txt}",
                    "today_checked": True,
                }
            return {
                "status": "ok",
                "message": "今日未签到，可点击「一键签到」领取当日经验",
                "headline": "今日未签到",
                "detail": "点击「一键签到」领取当日经验（+5 经验）",
                "today_checked": False,
            }

        if action == "ok":
            return {
                "status": "ok",
                "message": f"2345 签到成功：签到成功，获得 5 经验{streak_txt}",
                "headline": "签到成功，获得 5 经验",
                "detail": f"已连续签到 {streak} 天" if streak else "今日签到已完成",
                "today_checked": True,
                "last_sign_date": today_text(),
            }
        if action == "already":
            return {
                "status": "already",
                "message": f"今日已签到，无需重复签到{streak_txt}",
                "headline": "今日已签到" + (f"（连续签到 {streak} 天）" if streak else ""),
                "detail": f"今日已签到，无需重复签到{streak_txt}",
                "today_checked": True,
            }
        msg = action_msg or "未能识别签到状态"
        return {
            "status": "fail",
            "message": f"2345 签到失败：{msg}",
            "headline": "签到失败",
            "detail": msg,
        }
