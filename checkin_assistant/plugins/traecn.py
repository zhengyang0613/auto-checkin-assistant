"""Trae CN 多账号签到页（MultiAccountTab · traecn）.

登录沿用 05 号原样还原模板（traecn.js）；签到积分接口按原程序字符串表重建：
  https://api.trae.cn/trae/api/v2/ug/checkin_credits/status
  https://api.trae.cn/trae/api/v2/ug/checkin_credits/claim
模板：traecn_checkin.js（重建）
"""

from __future__ import annotations

from ..store import now_text, today_text
from .multi import MultiAccountPage


class TraeCnPage(MultiAccountPage):
    site_id = "traecn"
    js_template = "traecn_checkin.js"
    page_title = "Trae CN 多账号签到"
    page_subtitle = "每天自动领取 Trae CN 每日签到积分"
    info_text = (
        "登录 Trae CN 网页账号，程序通过网页登录态换取令牌后调用 Trae CN 每日签到接口（每日签到积分）。"
        "Trae CN 签到接口风控较严（高峰限流 / 设备校验），若提示限流或设备不被接受，请稍后重试或使用 Trae CN 客户端签到。"
    )
    add_label = "添加账号"
    add_hint = "请在内嵌浏览器中登录要添加的 Trae CN 账号（手机号验证码 / 扫码等），登录成功后窗口会自动关闭并保存到账号列表。"
    columns = [
        ("name", "账号"),
        ("phone", "手机号"),
        ("checkin", "今日签到"),
        ("credits", "签到积分"),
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
        elif acc.get("last_refresh"):
            ck = "今日未签到"
        else:
            ck = "—"
        credits = "—"
        if acc.get("credits") not in (None, "", 0, "0"):
            credits = f"+{acc.get('credits')}"
            if acc.get("extra_credits"):
                credits += f"（额外 {acc.get('extra_credits')}）"
        status = acc.get("status_text") or ("待查询" if not acc.get("last_refresh") else "会话有效")
        if acc.get("auth_expired"):
            status = "登录失效，请重新登录"
        return [
            str(acc.get("name") or "未命名账号"),
            str(acc.get("phone") or "—"),
            ck,
            credits,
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
        acc["checked_in"] = bool(data.get("checked_in") or data.get("did_checked_in"))
        acc["credits"] = int(data.get("credits") or 0)
        acc["extra_credits"] = int(data.get("extra_credits") or 0)
        acc["require_usage"] = bool(data.get("require_usage"))
        acc["today_checked"] = acc["checked_in"]
        if isinstance(data.get("usage"), dict):
            acc["usage"] = data["usage"]
        acc["last_refresh"] = now_text()

        action = str(data.get("action") or "none")
        action_msg = str(data.get("actionMsg") or "")
        facts: dict = {}

        if mode == "refresh":
            acc["status_text"] = "会话有效"
            return {"status": "ok", "message": "已刷新", "facts": facts}

        if action == "ok":
            acc["last_sign_date"] = today_text()
            acc["status_text"] = "会话有效"
            facts["checkin"] = "ok"
            credits = acc.get("credits") or 0
            extra = acc.get("extra_credits") or 0
            msg = f"签到成功，获得 {credits} 积分"
            if extra:
                msg += f"（额外 {extra}）"
            return {"status": "ok", "message": msg, "facts": facts}
        if action == "already":
            acc["last_sign_date"] = acc.get("last_sign_date") or today_text()
            acc["status_text"] = "会话有效"
            facts["checkin"] = "already"
            return {"status": "already", "message": "今日已签到，无需重复签到", "facts": facts}
        if action == "inactive":
            msg = action_msg or "Trae CN 签到活动当前未开启"
            acc["status_text"] = msg
            facts["checkin"] = "inactive"
            return {"status": "fail", "message": msg, "facts": facts}
        msg = action_msg or "签到失败"
        acc["status_text"] = msg
        facts["checkin"] = "error"
        return {"status": "fail", "message": msg, "facts": facts}
