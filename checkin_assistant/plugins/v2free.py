"""V2free 每日签到页（w1.soxo.top，SSPanel 面板）.

签到接口按站点实际行为重建：
  POST /user/checkin  → JSON { ret, msg, unflowtraffic, traffic, trafficInfo }
  GET  /user          → 用户中心页（读取“上次签到 / 剩余流量 / 已签到”状态；未登录 302 到 /auth/login）
登录通过内嵌浏览器完成（支持邮箱密码 / 两步验证码）：
  - 登录弹窗会自动勾选页面隐藏的「记住我」（remember_me），否则后台只发短效 Cookie（1 小时 ~ 1 天）
  - 站点在 Cloudflare 后面，签到偶发 503 / 人机验证 HTML：模板返回 challenge=true 时
    本插件等待几秒后重新导航 /user 再试（最多 2 次），避免直接报「HTTP 503」
模板：soxo.js（MODE = login / query / sign）
"""

from __future__ import annotations

import json

from PySide6.QtCore import QTimer

from .. import runtime
from ..js_templates import render
from ..store import today_text
from ..web import BrowserTask, BrowserTaskManager, debug_log
from .single import SinglePageBase

_USER_URL = "https://w1.soxo.top/user"
_MAX_CHALLENGE_RETRIES = 2


def _clean(text: str) -> str:
    return text.strip().rstrip("。.；; ")


class V2freePage(SinglePageBase):
    site_id = "v2free"
    page_title = "V2free 每日签到"
    page_subtitle = "每天自动签到领取 V2free 流量奖励"
    info_text = (
        "登录 V2free（SSPanel）账号后，程序会打开用户中心读取今日签到状态；"
        "未签到时自动调用 /user/checkin 领取每日流量奖励。"
        "登录时程序会自动勾选页面隐藏的「记住我」，让登录态保持更久（约 7 天）。"
    )
    login_hint = (
        "请在上方页面登录 V2free 账号（邮箱 + 密码，可填两步验证码）。"
        "程序会自动勾选被页面隐藏的「记住我」，登录态可保持约 7 天，无需每天重登。"
    )
    login_label = "登录 V2free 账号"
    query_label = "查询状态"
    sign_label = "一键签到"
    account_title = "V2free 账号"
    busy_query_text = "正在查询 V2free 签到状态..."
    guide_html = (
        "1. 点击「登录 V2free 账号」，在弹出的内嵌浏览器中输入邮箱、密码完成登录（如有两步验证码一并填写），"
        "登录成功后窗口会自动关闭并保存登录状态。<br>"
        "2. 点击「查询状态」读取用户中心的「上次签到 / 剩余流量」，判断今日是否已签到。<br>"
        "3. 点击「一键签到」调用站点签到接口领取每日流量奖励；若今日已签到会直接提示，不会重复请求。<br>"
        "4. 登录凭据仅保存在本机（独立浏览器 Profile + DPAPI 加密的 Cookie 快照），请勿泄露。"
    )

    def _execute(self, key: str, acc: dict) -> None:
        self._run_key = key
        self._run_attempt = 0
        self._submit_attempt(key)

    def _submit_attempt(self, key: str) -> None:
        expr = render("soxo.js", key)

        def on_result(ok: bool, text: str) -> None:
            data = None
            if ok:
                try:
                    data = json.loads(text)
                except Exception:
                    data = None
            # 站点在 Cloudflare 后面：503 / 人机验证页 → 等几秒重新导航 /user 再试
            if (
                ok
                and isinstance(data, dict)
                and data.get("challenge")
                and self._run_attempt < _MAX_CHALLENGE_RETRIES
            ):
                self._run_attempt += 1
                delay_ms = 5000 if self._run_attempt == 1 else 12000
                debug_log(
                    f"V2free: 站点返回 503/Cloudflare 验证，{delay_ms // 1000}s 后第 "
                    f"{self._run_attempt} 次重试（{key}）"
                )
                self.set_message(
                    f"站点返回 503 人机验证，{delay_ms // 1000} 秒后自动重试（第 {self._run_attempt} 次）..."
                )
                QTimer.singleShot(delay_ms, lambda: self._submit_attempt(key))
                return
            self._finish(self._apply(key, ok, text))

        BrowserTaskManager.instance().submit(BrowserTask(
            self.site, "default", _USER_URL, expr, on_result,
            timeout_ms=runtime.settings().timeout_sec() * 1000, title="V2free 每日签到",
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
        if data.get("challenge"):
            return {
                "status": "fail",
                "message": "V2free 返回 503 / 人机验证（Cloudflare），自动重试后仍未通过；"
                           "请稍后手动点一次「一键签到」，仍失败请重新登录 V2free 账号",
            }
        if data.get("error"):
            return {"status": "fail", "message": str(data.get("error"))}

        email = str(data.get("email") or "")
        last_checkin = str(data.get("lastCheckin") or "")
        traffic = str(data.get("traffic") or "")
        reward = str(data.get("reward") or "")
        checked = bool(data.get("checkedToday"))
        name = str(data.get("name") or email or "")
        result: dict = {"name": name}

        extra = []
        if last_checkin:
            extra.append(f"上次签到：{last_checkin}")
        if traffic:
            extra.append(f"剩余流量：{traffic}")
        detail_extra = ("；".join(extra)) if extra else "暂无签到记录"

        if key == "query":
            if checked:
                result.update({
                    "status": "ok",
                    "message": f"今日已签到{('（上次签到 ' + last_checkin + '）') if last_checkin else ''}",
                    "headline": "今日已签到",
                    "detail": detail_extra + "。",
                    "today_checked": True,
                })
            else:
                result.update({
                    "status": "ok",
                    "message": "今日未签到，可点击「一键签到」领取每日流量奖励",
                    "headline": "今日未签到",
                    "detail": detail_extra + "。点击「一键签到」领取每日流量奖励。",
                    "today_checked": False,
                })
            return result

        action = str(data.get("action") or "none")
        action_msg = str(data.get("actionMsg") or "")
        if action == "ok":
            reward_txt = reward or action_msg or "签到成功"
            result.update({
                "status": "ok",
                "message": f"V2free 签到成功：{reward_txt}",
                "headline": "签到成功",
                "detail": f"{_clean(reward_txt)}。{detail_extra}。",
                "today_checked": True,
                "last_sign_date": today_text(),
            })
            return result
        if action == "already":
            result.update({
                "status": "already",
                "message": "今日已签到，无需重复签到",
                "headline": "今日已签到",
                "detail": f"{_clean(action_msg or '今日已签到，无需重复签到')}。{detail_extra}。",
                "today_checked": True,
            })
            return result
        msg = action_msg or "请稍后重试"
        result.update({
            "status": "fail",
            "message": f"V2free 签到失败：{msg}",
            "headline": "签到失败",
            "detail": msg,
        })
        return result
