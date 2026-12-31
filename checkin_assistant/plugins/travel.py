"""派猫猫旅行签到页（WorkBuddyTravelPlugin）.

使用 03 号原样还原模板 workbuddy_travel.js（MODE=login / query / sign），
站点：https://www.workbuddy.cn
"""

from __future__ import annotations

import json

from .. import runtime
from ..js_templates import render
from ..sites import SITES
from ..store import today_text
from ..web import BrowserTask, BrowserTaskManager
from .single import SinglePageBase


def _fmt_remaining(seconds: float) -> str:
    seconds = max(0, int(seconds))
    if seconds < 60:
        return "不到 1 分钟"
    hours, minutes = divmod(seconds // 60, 60)
    if hours and minutes:
        return f"{hours} 小时 {minutes} 分钟"
    if hours:
        return f"{hours} 小时"
    return f"{minutes} 分钟"


class WorkBuddyTravelPage(SinglePageBase):
    site_id = "wbtravel"
    page_title = "派猫猫旅行签到"
    page_subtitle = "每天自动领取 WorkBuddy 派猫猫旅行奖励"
    info_text = (
        "在已登录的 WorkBuddy 网页会话里，程序会按服务端状态自动处理：猫猫已归来 → 领取旅行奖励并再次派出；"
        "今日尚未派出且未达上限 → 派出旅行；旅行中或今日已达上限 → 只提示状态。"
    )
    login_hint = "请在上方页面完成登录（微信扫码 / 手机号 / QQ / 邮箱等），登录成功后会自动继续"
    login_label = "登录 WorkBuddy 账号"
    query_label = "查询状态"
    sign_label = "派猫猫旅行"
    account_title = "WorkBuddy 账号"
    busy_query_text = "正在查询派猫猫旅行状态..."
    guide_html = (
        "1. 点击「登录 WorkBuddy 账号」，在弹出的网页中登录 WorkBuddy 账号（支持微信扫码、手机号、QQ、邮箱等），"
        "登录成功后程序会自动保存登录状态，下次启动无需重新登录。<br>"
        "2. 点击「查询状态」可查看猫猫当前是未派出、旅行中（含预计返回时间）还是已归来可领取奖励。<br>"
        "3. 点击「派猫猫旅行」会按服务端状态自动处理：猫猫已归来 → 领取旅行奖励积分并再次派出；"
        "今日尚未派出且未达上限 → 派出旅行；正在旅行中或今日已达上限 → 只提示状态，不会重复派出或领取。"
        "旅行时长随机为 1～4 小时，归来后才能领取奖励。<br>"
        "4. 本页面的登录状态与其它标签页相互独立，需要单独登录。<br>"
        "5. 登录凭据属于敏感信息，程序仅在本机保存（DPAPI 加密），请勿泄露。"
    )

    # ------------------------------------------------------------------ 执行
    def _execute(self, key: str, acc: dict) -> None:
        mode = "query" if key == "query" else "sign"
        expr = render("workbuddy_travel.js", mode)

        def on_result(ok: bool, text: str) -> None:
            self._finish(self._apply(key, ok, text))

        BrowserTaskManager.instance().submit(BrowserTask(
            self.site, "default", SITES[self.site]["home"], expr, on_result,
            timeout_ms=runtime.settings().timeout_sec() * 1000, title=self.page_title,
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

        result: dict = {"status": "ok", "message": "查询完成"}
        if data.get("who"):
            result["name"] = str(data.get("who"))

        travel = data.get("status") if isinstance(data.get("status"), dict) else {}
        if not travel and isinstance(data.get("before"), dict):
            travel = data.get("before")
        if not travel:
            travel = {}
        result["travel"] = travel
        headline, detail = self._travel_view(travel)
        result["headline"] = headline
        result["detail"] = detail

        if key == "query":
            result["today_checked"] = bool(
                travel.get("state") in ("traveling", "arrived")
                or travel.get("daily_limit_reached")
                or travel.get("claimedToday")
            )
            return result

        action = str(data.get("action") or "none")
        action_ok = bool(data.get("actionOk"))
        action_msg = str(data.get("actionMsg") or "")
        location = data.get("location") or ""
        if not location and isinstance(travel.get("location"), dict):
            location = travel["location"].get("name") or ""
        reward = int(data.get("reward") or travel.get("reward_credit") or 0)
        if action in ("claimed", "claimed_departed"):
            result["status"] = "ok"
            result["today_checked"] = True
            result["last_sign_date"] = today_text()
            if action == "claimed_departed":
                result["message"] = f"派猫猫旅行签到成功：已领取 {reward} 积分，并已再次派出"
            else:
                result["message"] = f"派猫猫旅行签到成功：已领取 {reward} 积分"
        elif action == "departed":
            result["status"] = "ok"
            result["today_checked"] = True
            result["last_sign_date"] = today_text()
            result["message"] = "派猫猫旅行签到成功：已派出猫猫去旅行" + (f"（目的地：{location}）" if location else "")
        elif action_ok:
            result["status"] = "already"
            if travel.get("daily_limit_reached") or travel.get("limit"):
                result["message"] = "派猫猫旅行：今日旅行次数已达上限，明天再来"
            elif str(travel.get("state") or "") == "traveling":
                result["message"] = "猫猫旅行中，无需重复派出"
            else:
                result["message"] = "派猫猫旅行：当前无需操作"
        else:
            result["status"] = "fail"
            result["message"] = action_msg or "派猫猫旅行失败：未能派出旅行，请稍后重试"
        return result

    def _travel_view(self, travel: dict) -> tuple[str, str]:
        state = str(travel.get("state") or "idle")
        loc = travel.get("location")
        loc_name = loc.get("name") if isinstance(loc, dict) else (str(loc) if loc else "")
        if state == "arrived":
            reward = int(travel.get("reward_credit") or travel.get("reward") or 0)
            return (
                "猫猫已归来，可领取奖励",
                f"猫猫已从{loc_name or '旅行地'}旅行归来，可领取 {reward} 积分。点击「派猫猫旅行」领取奖励并再次派出。",
            )
        if state == "traveling":
            arrive = float(travel.get("arrive_at") or 0)
            now = float(travel.get("server_now") or 0)
            remain = max(0.0, arrive - now) if arrive and now else 0.0
            suffix = f"，预计 {_fmt_remaining(remain)}后归来" if remain else ""
            return "猫猫旅行中", f"猫猫正在{loc_name or '旅行地'}旅行{suffix}。"
        if travel.get("daily_limit_reached") or travel.get("limit"):
            return "今日已达上限", "派猫猫旅行：今日旅行次数已达上限，明天再来。"
        return "今日未派出", "派猫猫旅行：今日尚未派出旅行，点击「派猫猫旅行」派出猫猫去旅行。"
