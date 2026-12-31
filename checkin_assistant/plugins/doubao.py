"""豆包多账号签到页（MultiAccountTab · doubao）.

使用 04 号原样还原的 JS 模板（doubao.js），MODE=login / sign / refresh。
"""

from __future__ import annotations

from ..store import now_text, today_text
from .multi import MultiAccountPage


class DoubaoPage(MultiAccountPage):
    site_id = "doubao"
    js_template = "doubao.js"
    page_title = "豆包多账号签到"
    page_subtitle = "每天自动领取豆包「免费领额度」每日签到奖励"
    info_text = (
        "登录豆包账号（手机号验证码 / 扫码），程序会在豆包「免费领额度」活动页上下文中调用活动接口完成每日签到。"
        "豆包签到活动仅对豆包电脑版开放，若接口提示「仅支持在豆包电脑版参与」或活动未开放，请以客户端内实际结果为准。"
    )
    add_label = "添加账号"
    add_hint = "请在内嵌浏览器中登录要添加的豆包账号（手机号验证码 / 扫码等），登录成功后窗口会自动关闭并保存到账号列表。"
    columns = [
        ("name", "账号"),
        ("phone", "手机号"),
        ("checkin", "今日签到"),
        ("reward", "今日奖励"),
        ("status", "状态"),
        ("last_sign", "上次签到"),
    ]
    stretch_cols = (0, 4)
    tooltip_cols = (4,)
    commands = [
        {"key": "refresh", "label": "刷新", "mode": "refresh"},
        {"key": "sign", "label": "一键签到", "mode": "sign", "primary": True},
    ]
    auto_mode = "sign"
    default_mode = "sign"

    def row_values(self, acc: dict) -> list[str]:
        if acc.get("auth_expired"):
            ck = "—"
        elif acc.get("today_checked"):
            ck = "今日已签到"
        elif acc.get("checkin_found") is False:
            ck = "未找到签到任务"
        elif acc.get("last_refresh"):
            ck = "今日未签到"
        else:
            ck = "—"
        reward = "—"
        if acc.get("reward") not in (None, "", 0, "0"):
            reward = f"+{acc.get('reward')} 积分"
        status = acc.get("status_text") or ("待查询" if not acc.get("last_refresh") else "会话有效")
        if acc.get("auth_expired"):
            status = "登录失效，请重新登录"
        return [
            str(acc.get("name") or "未命名账号"),
            str(acc.get("phone") or "—"),
            ck,
            reward,
            status,
            str(acc.get("last_sign_date") or "—"),
        ]

    def apply_result(self, acc: dict, mode: str, data: dict) -> dict:
        if not isinstance(data, dict):
            return {"status": "fail", "message": "返回数据异常，请稍后重试", "facts": {}}
        if data.get("authExpired"):
            acc["auth_expired"] = True
            acc["status_text"] = "登录失效，请重新登录"
            return {"status": "expired", "message": "登录已失效，请重新登录", "facts": {}, "login_expired": True}
        err = str(data.get("error") or "")
        if err:
            acc["status_text"] = err
            return {"status": "fail", "message": err, "facts": {}}

        acct = data.get("account") or {}
        if isinstance(acct, dict):
            if acct.get("uid"):
                acc["uid"] = str(acct.get("uid"))
            if acct.get("name"):
                acc["name"] = str(acct.get("name"))
            if acct.get("phone"):
                acc["phone"] = str(acct.get("phone"))
        acc["auth_expired"] = False
        acc["logged_in"] = True

        ck = data.get("checkin") or {}
        if isinstance(ck, dict) and ck:
            acc["checkin_found"] = bool(ck.get("found"))
            acc["today_checked"] = bool(ck.get("today"))
            acc["reward"] = ck.get("reward") or 0
            if ck.get("groupCode"):
                acc["group_code"] = ck.get("groupCode")
            if ck.get("campaignCode"):
                acc["campaign_code"] = ck.get("campaignCode")
            if ck.get("msg"):
                acc["checkin_msg"] = str(ck.get("msg"))
        acc["last_refresh"] = now_text()

        actions = data.get("actions") or {}
        action = str(actions.get("checkin") or "")
        action_msg = str(actions.get("checkinMsg") or "")
        facts: dict = {}

        if mode == "refresh":
            acc["status_text"] = "会话有效"
            return {"status": "ok", "message": "已刷新", "facts": facts}

        if action == "ok":
            acc["today_checked"] = True
            acc["last_sign_date"] = today_text()
            acc["status_text"] = "会话有效"
            facts["checkin"] = "ok"
            reward = int(acc.get("reward") or 0)
            msg = f"签到成功，获得 {reward} 积分" if reward else "已签到成功"
            return {"status": "ok", "message": msg, "facts": facts}
        if action == "already":
            acc["today_checked"] = True
            acc["last_sign_date"] = today_text()
            acc["status_text"] = "会话有效"
            facts["checkin"] = "already"
            return {"status": "already", "message": "今日已签到，无需重复签到", "facts": facts}
        msg = action_msg or str(acc.get("checkin_msg") or "") or "签到失败"
        acc["status_text"] = msg
        facts["checkin"] = "error"
        return {"status": "fail", "message": msg, "facts": facts}
