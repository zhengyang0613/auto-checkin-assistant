"""内嵌 JS 模板读取与占位符替换。"""

from __future__ import annotations

from functools import lru_cache

from .paths import resource_path


@lru_cache(maxsize=32)
def template(name: str) -> str:
    """读取 resources/js/<name> 的原始模板。"""
    return resource_path("js", name).read_text(encoding="utf-8")


def render(name: str, mode: str | None = None) -> str:
    text = template(name)
    if mode is not None:
        text = text.replace("__MODE__", mode)
    return text


def render_legacy(seed_key: str, seed_value: str, do_sign: bool) -> str:
    """02 号旧版模板：替换宿主占位符 /*SEED*/ 与 /*SIGN_CALL*/。"""
    import json

    text = template("workbuddy_legacy.js")
    text = text.replace("/*SEED*/", json.dumps([seed_key, seed_value]))
    if do_sign:
        call = "out.signResp = await call('/v2/billing/meter/daily-checkin');"
    else:
        call = ""
    text = text.replace("/*SIGN_CALL*/", call)
    return text
