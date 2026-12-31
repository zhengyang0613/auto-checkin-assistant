"""WorkBuddy 多账号签到页（WorkBuddyAccountsTab）.

使用 01 号原样还原的 JS 模板（workbuddy_all.js），按 MODE 区分：
  refresh / sign / travel / growth / all
原模板已包含：Buddy 加油站每日签到、成长任务领奖、派猫猫旅行。
"""

from __future__ import annotations

from .. import runtime
from ..store import now_text, today_text
from .multi import MultiAccountPage


def _ck_text(acc: dict) -> str:
    if acc.get("auth_expired"):
        return "—"
    if acc.get("today_checked"):
        return "今日已签到"
    if acc.get("checkin_found") is False:
        return "未找到签到活动"
    if acc.get("last_refresh"):
        return "今日未签到"
    return "—"


def _travel_text(travel: dict) -> str:
    if not isinstance(travel, dict) or not travel:
        return "—"
    state = str(travel.get("state") or "")
    if state == "arrived":
        return "已归来，可领取"
    if state == "traveling":
        loc = str(travel.get("location") or "")
        return f"旅行中（{loc}）" if loc else "旅行中"
    if travel.get("limit") or travel.get("daily_limit_reached"):
        return "今日已达上限"
    if travel.get("claimedToday"):
        return "今日已领取"
    if travel.get("action") in ("departed", "claimed_departed"):
        return "今日已派出"
    if state == "idle":
        return "今日未派出" if travel.get("arriveAt") is None else "未派出"
    if travel.get("actionMsg"):
        return str(travel.get("actionMsg"))[:18]
    return "—"


class WorkBuddyPage(MultiAccountPage):
    site_id = "workbuddy"
    js_template = "workbuddy_all.js"
    page_title = "WorkBuddy 多账号签到"
    page_subtitle = "每天自动领取 Buddy 加油站 100 积分"
    info_text = (
        "通过内嵌浏览器添加账号，会话经 Windows DPAPI 加密保存；程序会并行查询签到、成长奖励和派猫猫旅行状态，"
        "并按服务端状态执行签到、领奖和旅行。"
    )
    add_label = "添加账号"
    add_hint = (
        "在打开的网页里登录要添加的 WorkBuddy 账号（微信扫码 / 手机验证码），登录成功后自动保存到账号列表，"
        "想加几个就重复几次。每个账号独立保存登录态，切换账号运行时不会互相影响。"
    )
    columns = [
        ("name", "账号"),
        ("phone", "手机号"),
        ("checkin", "今日签到"),
        ("streak", "连续签到"),
        ("available", "可用积分"),
        ("growth", "成长奖励"),
        ("travel", "派猫猫旅行"),
        ("status", "状态"),
        ("last_sign", "上次签到"),
    ]
    stretch_cols = (0, 7)
    tooltip_cols = (7,)
    commands = [
        {"key": "refresh", "label": "刷新", "mode": "refresh"},
        {"key": "sign", "label": "一键签到", "mode": "sign", "primary": True},
        {"key": "travel", "label": "派猫猫旅行", "mode": "travel"},
        {"key": "growth", "label": "领成长奖励", "mode": "growth"},
        {"key": "all", "label": "自动任务", "mode": "all"},
    ]
    auto_mode = "all"
    default_mode = "sign"

    # ------------------------------------------------------------------ 表格
    def row_values(self, acc: dict) -> list[str]:
        growth = acc.get("growth") if isinstance(acc.get("growth"), dict) else {}
        travel = acc.get("travel") if isinstance(acc.get("travel"), dict) else {}
        growth_txt = "—"
        if growth:
            growth_txt = f"可领 {int(growth.get('claimable') or 0)} / 已领 {int(growth.get('claimed') or 0)}"
        available = "—"
        if acc.get("available_ok") and acc.get("available") is not None:
            available = str(acc.get("available"))
        elif acc.get("available") is not None:
            available = str(acc.get("available"))
        streak = f"{int(acc.get('streak') or 0)} 天" if acc.get("streak") else "—"
        status = acc.get("status_text") or ("待查询" if not acc.get("last_refresh") else "会话有效")
        if acc.get("auth_expired"):
            status = "登录失效，请重新登录"
        return [
            str(acc.get("name") or "未命名账号"),
            str(acc.get("phone") or "—"),
            _ck_text(acc),
            streak,
            available,
            growth_txt,
            _travel_text(travel),
            status,
            str(acc.get("last_sign_date") or "—"),
        ]

    # ------------------------------------------------------------------ 结果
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
            acc["checkin_active"] = bool(ck.get("active", True))
            acc["today_checked"] = bool(ck.get("today"))
            acc["streak"] = int(ck.get("streak") or 0)
            acc["daily_credit"] = ck.get("daily") or 0
            acc["today_credit"] = ck.get("todayCredit") or 0
            acc["total_credit"] = ck.get("total") or 0
            if ck.get("msg"):
                acc["checkin_msg"] = str(ck.get("msg"))
        if data.get("availableOk"):
            acc["available"] = data.get("available")
            acc["available_ok"] = True
        growth = data.get("growth")
        if isinstance(growth, dict):
            acc["growth"] = dict(growth)
        travel = data.get("travel")
        if isinstance(travel, dict):
            acc["travel"] = dict(travel)
        acc["last_refresh"] = now_text()

        actions = data.get("actions") or {}
        checkin_action = str(actions.get("checkin") or "")
        checkin_msg = str(actions.get("checkinMsg") or "")
        tr_action = str(travel.get("action") or "none") if isinstance(travel, dict) else "none"
        tr_ok = bool(travel.get("actionOk")) if isinstance(travel, dict) else False
        tr_msg = str(travel.get("actionMsg") or "") if isinstance(travel, dict) else ""
        tr_limit = bool(travel.get("limit")) if isinstance(travel, dict) else False

        facts: dict = {}
        if mode == "refresh":
            acc["status_text"] = "会话有效"
            return {"status": "ok", "message": "已刷新", "facts": facts}

        if mode == "sign":
            if checkin_action == "ok":
                acc["today_checked"] = True
                acc["last_sign_date"] = today_text()
                acc["status_text"] = "会话有效"
                credit = int(acc.get("today_credit") or 0)
                msg = f"签到成功（今日 +{credit} 积分）" if credit else "已签到成功"
                facts["checkin"] = "ok"
                return {"status": "ok", "message": msg, "facts": facts}
            if checkin_action == "already":
                acc["today_checked"] = True
                acc["last_sign_date"] = today_text()
                acc["status_text"] = "会话有效"
                facts["checkin"] = "already"
                return {"status": "already", "message": "今日已签到，无需重复签到", "facts": facts}
            if checkin_action == "inactive":
                msg = checkin_msg or "签到活动当前未开启"
                acc["status_text"] = msg
                facts["checkin"] = "inactive"
                return {"status": "fail", "message": msg, "facts": facts}
            msg = checkin_msg or "签到失败"
            acc["status_text"] = msg
            facts["checkin"] = "error"
            return {"status": "fail", "message": msg, "facts": facts}

        if mode == "travel":
            claimed = tr_action in ("claimed", "claimed_departed")
            departed = tr_action in ("departed", "claimed_departed")
            facts["claimed"] = 1 if claimed else 0
            facts["departed"] = 1 if departed else 0
            reward = 0
            if isinstance(travel, dict):
                reward = int(travel.get("claimedReward") or travel.get("reward") or 0)
            if tr_action == "claimed_departed":
                msg, status = f"派猫猫旅行：已领取 {reward} 积分，并已再次派出", "ok"
            elif tr_action == "claimed":
                msg, status = f"派猫猫旅行：已领取 {reward} 积分", "ok"
            elif tr_action == "departed":
                msg, status = "派猫猫旅行：已派出猫猫去旅行", "ok"
            elif tr_ok and tr_limit:
                msg, status = "派猫猫旅行：今日旅行次数已达上限，明天再来", "ok"
            elif tr_ok:
                state = str(travel.get("state") or "") if isinstance(travel, dict) else ""
                if state == "arrived":
                    msg = "派猫猫旅行：猫猫已归来，暂不可领取"
                elif state == "traveling":
                    msg = "猫猫旅行中"
                else:
                    msg = "派猫猫旅行：状态已刷新"
                status = "ok"
            else:
                msg, status = tr_msg or "派猫猫旅行失败", "fail"
            acc["status_text"] = "会话有效" if status == "ok" else msg
            return {"status": status, "message": msg, "facts": facts}

        if mode == "growth":
            gi = int(growth.get("claimed") or 0) if isinstance(growth, dict) else 0
            gc = int(growth.get("claimedCredits") or 0) if isinstance(growth, dict) else 0
            facts["claimed_items"] = gi
            facts["claimed_credits"] = gc
            acc["status_text"] = "会话有效"
            msg = f"领成长奖励完成：领取 {gi} 项奖励（共 {gc} 积分）"
            return {"status": "ok", "message": msg, "facts": facts}

        if mode == "all":
            claimed = tr_action in ("claimed", "claimed_departed")
            departed = tr_action in ("departed", "claimed_departed")
            gi = int(growth.get("claimed") or 0) if isinstance(growth, dict) else 0
            gc = int(growth.get("claimedCredits") or 0) if isinstance(growth, dict) else 0
            facts.update({
                "claimed": 1 if claimed else 0,
                "departed": 1 if departed else 0,
                "claimed_items": gi,
                "claimed_credits": gc,
            })
            ck_tag = checkin_action if checkin_action in ("ok", "already", "inactive", "error") else "error"
            facts["checkin"] = ck_tag
            if ck_tag == "ok":
                acc["today_checked"] = True
                acc["last_sign_date"] = today_text()
                acc["status_text"] = "会话有效"
                return {"status": "ok", "message": "自动任务完成", "facts": facts}
            if ck_tag == "already":
                acc["today_checked"] = True
                acc["last_sign_date"] = today_text()
                acc["status_text"] = "会话有效"
                return {"status": "already", "message": "自动任务完成", "facts": facts}
            acc["status_text"] = checkin_msg or "自动任务失败"
            return {"status": "fail", "message": acc["status_text"], "facts": facts}

        return {"status": "ok", "message": "完成", "facts": facts}

    # ------------------------------------------------------------------ 汇总
    def summarize(self, mode: str, results: list[dict]) -> str:
        ok_count = sum(1 for r in results if r["status"] == "ok")
        already = sum(1 for r in results if r["status"] == "already")
        fail = sum(1 for r in results if r["status"] in ("fail", "expired"))
        if mode == "refresh":
            return f"刷新完成：成功 {ok_count + already} 个，失败 {fail} 个"
        if mode == "travel":
            claimed = sum(int(r["facts"].get("claimed") or 0) for r in results)
            departed = sum(int(r["facts"].get("departed") or 0) for r in results)
            return f"派猫猫旅行完成：领取奖励 {claimed} 个，派出旅行 {departed} 个，失败 {fail} 个"
        if mode == "growth":
            items = sum(int(r["facts"].get("claimed_items") or 0) for r in results)
            credits = sum(int(r["facts"].get("claimed_credits") or 0) for r in results)
            return f"领成长奖励完成：领取 {items} 项奖励（共 {credits} 积分），失败 {fail} 个"
        if mode == "all":
            c_ok = sum(1 for r in results if r["facts"].get("checkin") == "ok")
            c_already = sum(1 for r in results if r["facts"].get("checkin") == "already")
            c_fail = sum(
                1 for r in results
                if r["status"] in ("expired", "fail") and r["facts"].get("checkin") not in ("ok", "already")
            )
            claimed = sum(int(r["facts"].get("claimed") or 0) for r in results)
            departed = sum(int(r["facts"].get("departed") or 0) for r in results)
            items = sum(int(r["facts"].get("claimed_items") or 0) for r in results)
            credits = sum(int(r["facts"].get("claimed_credits") or 0) for r in results)
            return (
                f"自动任务完成：签到 成功 {c_ok} / 已签 {c_already} / 失败 {c_fail}；"
                f"派猫猫旅行 领取 {claimed}、派出 {departed}；"
                f"成长奖励 领取 {items} 项（{credits} 积分）"
            )
        return f"签到完成：成功 {ok_count} / 已签 {already} / 失败 {fail}"
