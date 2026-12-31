"""百度贴吧签到核心（纯 HTTP 逻辑，便于单测）.

端点（来自原程序字符串表）：
  https://tieba.baidu.com/dc/common/tbs          获取 tbs
  https://tieba.baidu.com/mo/q/newmoindex        关注的贴吧列表
  https://tieba.baidu.com/sign/add               贴吧签到（ie=utf-8 & kw & tbs）
"""

from __future__ import annotations

import threading
import time
import urllib.parse
from datetime import datetime

import requests

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36"
)
BASE = "https://tieba.baidu.com"


class TiebaError(Exception):
    """贴吧接口异常（message 可直接展示给用户）."""


class TiebaAuthError(TiebaError):
    """BDUSS 无效或已过期."""


def _session(bduss: str) -> requests.Session:
    session = requests.Session()
    session.headers.update({
        "User-Agent": UA,
        "Referer": "https://tieba.baidu.com/",
        "Accept": "application/json, text/plain, */*",
    })
    session.cookies.set("BDUSS", (bduss or "").strip(), domain=".tieba.baidu.com", path="/")
    return session


def _json(resp: requests.Response, what: str) -> dict:
    try:
        data = resp.json()
    except Exception as exc:  # noqa: BLE001
        raise TiebaError(f"{what}失败，返回数据异常") from exc
    if not isinstance(data, dict):
        raise TiebaError(f"{what}失败，返回数据异常")
    return data


def get_tbs(session: requests.Session) -> str:
    try:
        resp = session.get(BASE + "/dc/common/tbs", timeout=15)
    except requests.RequestException as exc:
        raise TiebaError("无法连接贴吧接口，请检查网络后重试") from exc
    data = _json(resp, "获取 tbs ")
    tbs = str(data.get("tbs") or "")
    if not tbs:
        raise TiebaAuthError("登录校验失败：BDUSS 无效或已过期")
    return tbs


def _fetch_index(session: requests.Session) -> dict:
    try:
        resp = session.get(BASE + "/mo/q/newmoindex", timeout=15)
    except requests.RequestException as exc:
        raise TiebaError("无法连接贴吧接口，请检查网络后重试") from exc
    data = _json(resp, "获取贴吧列表")
    if data.get("no") not in (0, "0", None):
        raise TiebaError(str(data.get("error") or "获取贴吧列表失败"))
    payload = data.get("data") or {}
    if not isinstance(payload, dict):
        payload = {}
    return payload


def _parse_forums(payload: dict) -> list[dict]:
    out: list[dict] = []
    like = payload.get("like_forum") or []
    if not isinstance(like, list):
        return out
    for item in like:
        if not isinstance(item, dict):
            continue
        name = str(item.get("forum_name") or item.get("name") or "").strip()
        if not name:
            continue
        flag = item.get("is_sign")
        if flag is None:
            flag = item.get("is_sign_in")
        out.append({"name": name, "is_sign": int(flag) if isinstance(flag, (int, float, str)) and str(flag).isdigit() else (1 if flag else 0)})
    return out


def _signed_count(payload: dict, forums: list[dict]) -> int:
    if any(f.get("is_sign") for f in forums):
        return sum(1 for f in forums if f.get("is_sign"))
    info = payload.get("sign_info")
    if isinstance(info, dict):
        for key in ("signed_num", "signed_count", "sign_num", "already_signature"):
            value = info.get(key)
            if isinstance(value, (int, float)) or (isinstance(value, str) and value.isdigit()):
                return int(value)
    return 0


def tieba_verify(bduss: str) -> dict:
    """校验 BDUSS 是否有效。"""
    if not (bduss or "").strip():
        return {"ok": False, "message": "BDUSS 不能为空"}
    try:
        session = _session(bduss)
        get_tbs(session)
        return {"ok": True, "message": "登录校验成功"}
    except TiebaAuthError:
        return {"ok": False, "message": "BDUSS 无效或已过期，未能登录贴吧，请检查后重试。"}
    except TiebaError as exc:
        return {"ok": False, "message": str(exc)}
    except Exception:  # noqa: BLE001
        return {"ok": False, "message": "登录校验失败：BDUSS 无效或已过期"}


def tieba_query(bduss: str) -> dict:
    session = _session(bduss)
    get_tbs(session)
    payload = _fetch_index(session)
    forums = _parse_forums(payload)
    total = len(forums)
    if total == 0:
        return {
            "status": "ok",
            "message": "没有关注任何贴吧",
            "headline": "没有关注任何贴吧",
            "detail": "请先在贴吧关注想要签到的贴吧。",
            "today_checked": False,
        }
    signed = min(total, _signed_count(payload, forums))
    if signed >= total:
        message = f"所有关注的贴吧今日已签到，无需重复签到（共 {total} 个）"
        detail = "关注的贴吧今日已全部签到。"
    else:
        message = f"今日已签到 {signed} / {total} 个贴吧，可点击「一键签到」签到"
        detail = f"还有 {total - signed} 个贴吧未签到。"
    return {
        "status": "ok",
        "message": message,
        "headline": f"今日已签到 {signed} / {total} 个贴吧",
        "detail": detail,
        "today_checked": signed > 0,
        "signed": signed,
        "total": total,
    }


def tieba_sign(bduss: str, stop_event: threading.Event | None = None, progress=None) -> dict:
    session = _session(bduss)
    tbs = get_tbs(session)
    payload = _fetch_index(session)
    forums = _parse_forums(payload)
    total = len(forums)
    if total == 0:
        return {
            "status": "fail",
            "message": "没有关注的贴吧，无法签到",
            "headline": "没有关注的贴吧",
            "detail": "请先在贴吧关注想要签到的贴吧。",
        }
    base_signed = min(total, _signed_count(payload, forums))
    pending = [f for f in forums if not f.get("is_sign")]
    if not pending:
        return {
            "status": "already",
            "message": f"所有关注的贴吧今日已签到，无需重复签到（共 {total} 个）",
            "headline": f"今日已签到 {total} / {total} 个贴吧",
            "detail": "关注的贴吧今日已全部签到。",
            "today_checked": True,
            "signed": total,
            "total": total,
        }
    ok = fail = 0
    errors: list[str] = []
    today = datetime.now().strftime("%Y-%m-%d")
    for idx, forum in enumerate(pending):
        if stop_event is not None and stop_event.is_set():
            return {
                "status": "fail" if ok == 0 else "ok",
                "message": f"已停止本次签到：成功 {ok} 个，失败 {fail} 个",
                "headline": f"今日已签到 {base_signed + ok} / {total} 个贴吧",
                "detail": "；".join(errors[:3]),
                "today_checked": (base_signed + ok) > 0,
                "signed": base_signed + ok,
                "total": total,
            }
        name = forum["name"]
        try:
            resp = session.post(
                BASE + "/sign/add",
                data={"ie": "utf-8", "kw": name, "tbs": tbs},
                headers={"Referer": "https://tieba.baidu.com/f?kw=" + urllib.parse.quote(name)},
                timeout=15,
            )
            data = _json(resp, f"签到「{name}」")
            no = data.get("no")
            err = str(data.get("error") or (data.get("data") or {}).get("errmsg") or "")
            if no in (0, "0") or "已经签到" in err or "已签" in err or "already" in err.lower():
                ok += 1
            else:
                fail += 1
                errors.append(f"{name}：{err or ('错误码 ' + str(no))}")
        except TiebaError as exc:
            fail += 1
            errors.append(str(exc))
        except requests.RequestException as exc:
            fail += 1
            errors.append(f"{name}：{exc}")
        if progress is not None:
            try:
                progress(idx + 1, len(pending), name)
            except Exception:
                pass
        time.sleep(0.35)

    signed_total = base_signed + ok
    if signed_total > total:
        signed_total = total
    message = f"贴吧签到完成：成功 {ok} 个，失败 {fail} 个（今日已签到共 {signed_total} 个）"
    if fail and ok == 0:
        return {
            "status": "fail",
            "message": message,
            "headline": f"今日已签到 {signed_total} / {total} 个贴吧",
            "detail": "；".join(errors[:3]) or "贴吧签到失败，请稍后重试",
            "today_checked": signed_total > 0,
            "signed": signed_total,
            "total": total,
        }
    return {
        "status": "ok",
        "message": message,
        "headline": f"今日已签到 {signed_total} / {total} 个贴吧",
        "detail": ("关注的贴吧今日已全部签到。" if signed_total >= total else ("；".join(errors[:3]) or "部分贴吧未签到。")),
        "today_checked": True,
        "last_sign_date": today,
        "signed": signed_total,
        "total": total,
    }
