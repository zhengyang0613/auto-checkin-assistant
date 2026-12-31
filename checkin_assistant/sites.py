"""站点清单与登录判定规则.

站点 ID 与逆向所得保持一致：workbuddy / wbtravel / tieba / pojie52 / nav2345 /
doubao / traecn。各站点 URL 来自原程序字符串表。
"""

from __future__ import annotations

SITES: dict[str, dict] = {
    "workbuddy": {
        "name": "WorkBuddy 多账号签到",
        "title": "WorkBuddy 多账号签到",
        "subtitle": "每天自动领取 Buddy 加油站 100 积分",
        "home": "https://www.workbuddy.cn/profile/growth-center",
        "login_url": "https://www.workbuddy.cn/profile/growth-center",
        "origin": "https://www.workbuddy.cn",
    },
    "wbtravel": {
        "name": "派猫猫旅行签到",
        "title": "派猫猫旅行签到",
        "subtitle": "每天自动领取 WorkBuddy 派猫猫旅行奖励",
        "home": "https://www.workbuddy.cn/profile/growth-center",
        "login_url": "https://www.workbuddy.cn/",
        "origin": "https://www.workbuddy.cn",
    },
    "doubao": {
        "name": "豆包多账号签到",
        "title": "豆包多账号签到",
        "subtitle": "每天自动领取豆包「免费领额度」每日签到奖励",
        "home": "https://www.doubao.com/pc/agent-explore",
        "login_url": "https://www.doubao.com/login",
        "origin": "https://www.doubao.com",
    },
    "traecn": {
        "name": "Trae CN 多账号签到",
        "title": "Trae CN 多账号签到",
        "subtitle": "每天自动领取 Trae CN 每日签到积分",
        "home": "https://www.trae.cn/",
        "login_url": "https://www.trae.cn/login",
        "origin": "https://www.trae.cn",
    },
    "tieba": {
        "name": "百度贴吧签到",
        "title": "百度贴吧签到",
        "subtitle": "签到所有关注的贴吧",
        "home": "https://tieba.baidu.com/",
        "login_url": "https://passport.baidu.com/v2/?login",
        "origin": "https://tieba.baidu.com",
    },
    "pojie52": {
        "name": "吾爱破解签到",
        "title": "吾爱破解签到",
        "subtitle": "每日签到红包任务",
        "home": "https://www.52pojie.cn/",
        "login_url": "https://www.52pojie.cn/member.php?mod=logging&action=login",
        "origin": "https://www.52pojie.cn",
    },
    "nav2345": {
        "name": "2345 每日签到",
        "title": "2345 每日签到",
        "subtitle": "每天自动领取 2345 每日签到经验",
        "home": "https://jifen.2345.com/",
        "login_url": "https://jifen.2345.com/",
        "origin": "https://jifen.2345.com",
    },
    "v2free": {
        "name": "V2free 每日签到",
        "title": "V2free 每日签到",
        "subtitle": "每天自动签到领取 V2free 流量奖励",
        "home": "https://w1.soxo.top/user",
        "login_url": "https://w1.soxo.top/user",
        "origin": "https://w1.soxo.top",
    },
}

# 侧边导航顺序
NAV_ORDER = ["workbuddy", "wbtravel", "doubao", "traecn", "tieba", "pojie52", "nav2345", "v2free"]

# 仅单账号的站点（C++ 插件侧）
SINGLE_ACCOUNT_SITES = ("wbtravel", "tieba", "pojie52", "nav2345", "v2free")

# 多账号站点
MULTI_ACCOUNT_SITES = ("workbuddy", "doubao", "traecn")


def site_name(site: str) -> str:
    return SITES.get(site, {}).get("name", site)
