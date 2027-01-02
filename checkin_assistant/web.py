"""内嵌浏览器内核（QtWebEngine）.

对应原程序里的 WebView2 封装：
  - 每个账号独立 Profile（profiles/<site>/<account>/），登录态持久化
  - WebLoginDialog  内嵌浏览器登录窗口，轮询 Cookie / 页面探针自动判定登录成功
  - BrowserTaskManager  后台串行执行 JS 模板（页面上下文注入 → 轮询 window.__wvTask）
"""

from __future__ import annotations

import json
import shutil
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Callable

from PySide6.QtCore import QObject, QTimer, QUrl, Signal
from PySide6.QtNetwork import QNetworkCookie
from PySide6.QtWebEngineCore import (
    QWebEnginePage, QWebEngineProfile, QWebEngineSettings, QWebEngineUrlRequestInterceptor,
)
from PySide6.QtWebEngineWidgets import QWebEngineView
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget,
)

from . import runtime
from .js_templates import render
from .paths import ensure_dir
from .sites import SITES, site_name

# ---------------------------------------------------------------------------
# Profile 管理
# ---------------------------------------------------------------------------

_PROFILES: dict[tuple[str, str], QWebEngineProfile] = {}
_INTERCEPTORS: dict[tuple[str, str], "ThirdPartyBlocker"] = {}

# 页面里会拖慢加载的第三方资源：国内网络直连时连接挂起，主文档的 load 事件迟迟不触发，
# 表现为「页面一直在加载」或「页面加载中断」。这些只是翻译/统计/客服挂件，拦掉不影响
# 页面 DOM、接口请求和登录态。
_BLOCKED_HOSTS = (
    "translate.google.com",
    "translate.googleapis.com",
    "translate.google.cn",
    "gtranslate.net",
    "static.cloudflareinsights.com",
    "css.v2ai.top",  # V2free 右下角客服挂件
)


def is_blocked_host(host: str) -> bool:
    host = (host or "").lower()
    return any(host == b or host.endswith("." + b) for b in _BLOCKED_HOSTS)


class ThirdPartyBlocker(QWebEngineUrlRequestInterceptor):
    """拦截无关第三方资源，避免主页面 load 事件被拖住。"""

    def interceptRequest(self, info) -> None:  # noqa: N802
        try:
            host = info.requestUrl().host()
        except Exception:
            return
        if is_blocked_host(host):
            info.block(True)

# 探针模板（登录判定用各站点的 MODE=login）
PROBE_TEMPLATES = {
    "workbuddy": "workbuddy_all.js",
    "wbtravel": "workbuddy_travel.js",
    "doubao": "doubao.js",
    "traecn": "traecn.js",
    "v2free": "soxo.js",
}

# Cookie 判定站点
COOKIE_SITES = {
    "tieba": "BDUSS",
    "pojie52": "_auth",
    "nav2345": "ticket",
}


def profile_dir(site: str, acc_id: str | None) -> Path:
    return runtime.data_dir() / "profiles" / site / (acc_id or "_login")


def get_profile(site: str, acc_id: str | None) -> QWebEngineProfile:
    key = (site, acc_id or "_login")
    cached = _PROFILES.get(key)
    if cached is not None:
        return cached
    base = ensure_dir(profile_dir(site, acc_id))
    cache = ensure_dir(base / "cache")
    storage_name = f"{site}-{acc_id or 'login'}-{uuid.uuid4().hex[:8]}"
    prof = QWebEngineProfile(storage_name)
    prof.setPersistentStoragePath(str(base))
    prof.setCachePath(str(cache))
    prof.setPersistentCookiesPolicy(QWebEngineProfile.PersistentCookiesPolicy.ForcePersistentCookies)
    prof.setHttpCacheMaximumSize(64 * 1024 * 1024)
    settings = prof.settings()
    settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptEnabled, True)
    settings.setAttribute(QWebEngineSettings.WebAttribute.LocalStorageEnabled, True)
    settings.setAttribute(QWebEngineSettings.WebAttribute.JavascriptCanOpenWindows, True)
    settings.setAttribute(QWebEngineSettings.WebAttribute.PluginsEnabled, False)
    blocker = ThirdPartyBlocker(prof)
    prof.setUrlRequestInterceptor(blocker)
    _INTERCEPTORS[key] = blocker
    _PROFILES[key] = prof
    return prof


def clear_profile(site: str, acc_id: str | None, delete_dir: bool = True) -> None:
    """退出账号：清空 Cookie/缓存，可选删除 Profile 目录。"""
    key = (site, acc_id or "_login")
    _INTERCEPTORS.pop(key, None)
    prof = _PROFILES.pop(key, None)
    if prof is not None:
        try:
            prof.cookieStore().deleteAllCookies()
            prof.clearHttpCache()
        except Exception:
            pass
        prof.deleteLater()
    if delete_dir:
        path = profile_dir(site, acc_id)

        def _rm() -> None:
            shutil.rmtree(path, ignore_errors=True)

        QTimer.singleShot(600, _rm)


# ---------------------------------------------------------------------------
# 调试日志（webview-debug.log）
# ---------------------------------------------------------------------------

def debug_log(text: str) -> None:
    try:
        logs = ensure_dir(runtime.data_dir() / "logs")
        line = f"[{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}] {text}\n"
        with open(logs / "webview-debug.log", "a", encoding="utf-8") as fh:
            fh.write(line)
    except Exception:
        pass


# ---------------------------------------------------------------------------
# Cookie 采集
# ---------------------------------------------------------------------------

class CookieCollector(QObject):
    def __init__(self, profile: QWebEngineProfile, parent: QObject | None = None):
        super().__init__(parent)
        self.cookies: dict[str, QNetworkCookie] = {}
        self._store = profile.cookieStore()
        self._store.cookieAdded.connect(self._on_cookie_added)
        self._store.loadAllCookies()

    @staticmethod
    def _to_text(value) -> str:
        try:
            return bytes(value).decode("utf-8", "ignore")
        except Exception:
            return str(value)

    def _on_cookie_added(self, cookie: QNetworkCookie) -> None:
        name = self._to_text(cookie.name())
        self.cookies[name] = cookie

    def value(self, name: str) -> str:
        cookie = self.cookies.get(name)
        return self._to_text(cookie.value()) if cookie is not None else ""

    def has_suffix(self, suffix: str) -> bool:
        return any(name.endswith(suffix) and self.value(name) for name in self.cookies)

    def snapshot(self) -> list[dict]:
        out: list[dict] = []
        for name, cookie in self.cookies.items():
            try:
                out.append({
                    "name": name,
                    "value": self._to_text(cookie.value()),
                    "domain": cookie.domain(),
                    "path": cookie.path(),
                    "secure": bool(cookie.isSecure()),
                    "httpOnly": bool(cookie.isHttpOnly()),
                })
            except Exception:
                continue
        return out


# ---------------------------------------------------------------------------
# Promise → window.__wvTask 桥（与原程序 WebTaskDialog 同款思路）
# ---------------------------------------------------------------------------

_WRAPPER = """(function(){
  var __id='__ID__';
  window.__wvTask={id:__id,done:false,ok:false,result:''};
  try{
    Promise.resolve((__EXPR__)()).then(function(r){
      if(window.__wvTask&&window.__wvTask.id===__id){
        window.__wvTask={id:__id,done:true,ok:true,result:(typeof r==='string')?r:JSON.stringify(r)};
      }
    },function(e){
      if(window.__wvTask&&window.__wvTask.id===__id){
        window.__wvTask={id:__id,done:true,ok:false,result:String(e&&e.message?e.message:e)};
      }
    });
  }catch(e){window.__wvTask={id:__id,done:true,ok:false,result:String(e)};}
})();"""


class JsTask(QObject):
    """在指定页面执行一段 async 函数表达式并等待其 Promise 结果。"""

    finished = Signal(bool, str)

    def __init__(self, view: QWebEngineView, expr: str, timeout_ms: int, parent: QObject | None = None):
        super().__init__(parent)
        self.view = view
        self.task_id = uuid.uuid4().hex[:10]
        self._done = False
        self._timer = QTimer(self)
        self._timer.setInterval(250)
        self._timer.timeout.connect(self._poll)
        self._deadline = time.monotonic() + max(5.0, timeout_ms / 1000.0)
        script = _WRAPPER.replace("__ID__", self.task_id).replace("__EXPR__", expr)
        self._timer.start()
        view.page().runJavaScript(script)

    def _poll(self) -> None:
        if self._done:
            return
        if time.monotonic() > self._deadline:
            self._finish(False, "处理超时，请检查网络后重试")
            return
        self.view.page().runJavaScript("JSON.stringify(window.__wvTask||null)", self._on_state)

    def _on_state(self, raw) -> None:
        if self._done or not raw or not isinstance(raw, str):
            return
        try:
            state = json.loads(raw)
        except Exception:
            return
        if not isinstance(state, dict):
            return
        if state.get("done") and state.get("id") == self.task_id:
            self._finish(bool(state.get("ok")), str(state.get("result") or ""))

    def _finish(self, ok: bool, text: str) -> None:
        if self._done:
            return
        self._done = True
        self._timer.stop()
        self.finished.emit(ok, text)

    def cancel(self) -> None:
        self._done = True
        self._timer.stop()


# ---------------------------------------------------------------------------
# 后台任务管理器（串行队列，对应原程序同一时刻只允许一个浏览器任务）
# ---------------------------------------------------------------------------

class BrowserTask:
    def __init__(
        self,
        site: str,
        acc_id: str | None,
        url: str,
        expr: str,
        callback: Callable[[bool, str], None],
        timeout_ms: int = 60000,
        title: str = "",
    ):
        self.site = site
        self.acc_id = acc_id
        self.url = url
        self.expr = expr
        self.callback = callback
        self.timeout_ms = timeout_ms
        self.title = title or site_name(site)
        self.view: QWebEngineView | None = None
        self.js_task: JsTask | None = None
        self.load_timer: QTimer | None = None
        self.ready_timer: QTimer | None = None
        self.finished = False
        self.started = False


class BrowserTaskManager(QObject):
    _instance: "BrowserTaskManager | None" = None

    @classmethod
    def instance(cls) -> "BrowserTaskManager":
        if cls._instance is None:
            cls._instance = cls()
        return cls._instance

    def __init__(self):
        super().__init__()
        self.queue: list[BrowserTask] = []
        self.current: BrowserTask | None = None

    def busy(self) -> bool:
        return self.current is not None or bool(self.queue)

    def submit(self, task: BrowserTask) -> None:
        self.queue.append(task)
        self._next()

    def _next(self) -> None:
        if self.current is not None or not self.queue:
            return
        task = self.queue.pop(0)
        self.current = task
        self._start(task)

    def _start(self, task: BrowserTask) -> None:
        debug_log(f"Task: Navigate {task.title} ({task.url})")
        try:
            profile = get_profile(task.site, task.acc_id)
        except Exception as exc:  # noqa: BLE001
            self._fail(task, f"无法创建浏览器会话：{exc}")
            return
        view = QWebEngineView()
        view.setWindowTitle(task.title)
        view.resize(1120, 780)
        page = QWebEnginePage(profile, view)
        view.setPage(page)
        task.view = view

        timer = QTimer(self)
        timer.setSingleShot(True)
        timer.setInterval(35000)
        timer.timeout.connect(lambda: self._fail(task, "页面加载超时，请检查网络后重试"))
        task.load_timer = timer
        timer.start()

        ready_timer = QTimer(self)
        ready_timer.setInterval(2500)
        task.ready_timer = ready_timer

        def begin() -> None:
            if task.finished or task.started:
                return
            task.started = True
            timer.stop()
            ready_timer.stop()
            QTimer.singleShot(900, lambda: self._run_js(task))

        def on_loaded(ok: bool) -> None:
            if task.finished:
                return
            url = page.url().toString()
            debug_log(f"Task: loadFinished ok={ok} url={url}")
            if not ok and (not url or url == "about:blank"):
                # 初始 about:blank 被正式跳转打断时会出现一次 ok=False，忽略
                return
            if not ok:
                self._fail(task, "页面加载失败，请检查网络后重试")
                return
            begin()

        def on_state(raw) -> None:
            if task.finished or task.started or not isinstance(raw, str):
                return
            try:
                state = json.loads(raw)
            except Exception:
                return
            href = str(state.get("href") or "")
            if href.startswith(("http://", "https://")) and state.get("ready") in ("interactive", "complete"):
                debug_log(f"Task: page ready by probe url={href}")
                begin()

        def check_ready() -> None:
            if task.finished or task.started:
                ready_timer.stop()
                return
            page.runJavaScript(
                "JSON.stringify({href:location.href,ready:document.readyState})", on_state
            )

        page.loadFinished.connect(on_loaded)
        ready_timer.timeout.connect(check_ready)
        ready_timer.start()
        page.load(QUrl(task.url))

    def _run_js(self, task: BrowserTask) -> None:
        if task.finished or task.view is None or task.js_task is not None:
            return
        debug_log(f"Task: RunScript id={task.site}/{task.acc_id}")
        task.js_task = JsTask(task.view, task.expr, task.timeout_ms, self)
        task.js_task.finished.connect(lambda ok, text: self._complete(task, ok, text))

    def _fail(self, task: BrowserTask, message: str) -> None:
        self._complete(task, False, message)

    def _complete(self, task: BrowserTask, ok: bool, text: str) -> None:
        if task.finished:
            return
        task.finished = True
        debug_log(f"Task: Finish ok={ok} text={text[:200]}")
        if task.load_timer is not None:
            task.load_timer.stop()
        if task.ready_timer is not None:
            task.ready_timer.stop()
        if task.js_task is not None:
            task.js_task.cancel()
        if task.view is not None:
            try:
                task.view.close()
            except Exception:
                pass
            try:
                task.view.deleteLater()
            except Exception:
                pass
        callback = task.callback
        self.current = None
        try:
            callback(ok, text)
        except Exception as exc:  # noqa: BLE001
            debug_log(f"Task: callback error {exc}")
        QTimer.singleShot(300, self._next)


# ---------------------------------------------------------------------------
# 登录窗口
# ---------------------------------------------------------------------------

_LOGIN_HINTS = {
    "workbuddy": "请在上方页面完成登录（微信扫码 / 手机验证码等），登录成功后会自动继续",
    "wbtravel": "请在上方页面完成登录（微信扫码 / 手机号 / QQ / 邮箱等），登录成功后会自动继续",
    "doubao": "请在上方页面完成登录（手机号验证码 / 扫码等），登录成功后会自动继续",
    "traecn": "请在上方页面完成登录（手机号验证码 / 扫码等），登录成功后会自动继续",
    "tieba": "请在下方网页中登录百度账号（支持账号密码或扫码）。登录成功后程序会自动校验并保存登录状态。",
    "pojie52": "请在下方网页中登录吾爱破解账号（支持用户名密码、安全提问）。登录成功后程序会自动保存登录状态。",
    "nav2345": "请在下方网页中登录 2345 账号（支持手机号验证码、密码）。登录成功后程序会自动保存登录状态。",
    "v2free": "请在上方页面登录 V2free 账号（邮箱 + 密码，可填两步验证码）。程序会自动勾选页面隐藏的「记住我」，"
              "登录态可保持约 7 天，无需每天重登。",
}

# 自动勾选登录页的「记住我 / 保持登录」：
# V2free（SSPanel）把「记住我」复选框用 display:none 藏起来了，不勾选时后台只发短效 Cookie
# （旧版 SSPanel 1 天，新版 1 小时）；勾选后后台按 rememberMeDuration 发放（默认 7 天）。
# 其它站点若有同名复选框一并勾上，也能延长登录态。
_REMEMBER_JS = """(function(){
  try{
    var el = document.getElementById('remember_me') ||
             document.querySelector('input[name="remember_me"][type="checkbox"]') ||
             document.querySelector('input[name="remember_me"]');
    if (!el) return 'none';
    if (!el.checked) {
      el.checked = true;
      try { el.dispatchEvent(new Event('change', {bubbles: true})); } catch(e){}
      try { el.dispatchEvent(new Event('input', {bubbles: true})); } catch(e){}
    }
    return el.checked ? 'checked' : 'unchecked';
  }catch(e){ return 'err:' + e; }
})()"""


def _parse_probe(site: str, data: dict) -> tuple[bool, dict]:
    if not isinstance(data, dict):
        return False, {}
    if site == "workbuddy":
        acc = data.get("account") or {}
        if not data.get("authExpired") and (acc.get("uid") or acc.get("name") or acc.get("phone")):
            return True, {"uid": acc.get("uid", ""), "name": acc.get("name", ""), "phone": acc.get("phone", "")}
    elif site == "wbtravel":
        if not data.get("authExpired") and not data.get("error") and (data.get("who") or data.get("before") or data.get("status")):
            return True, {"name": data.get("who") or "WorkBuddy 账号"}
    elif site == "doubao":
        acc = data.get("account") or {}
        if data.get("loginOk"):
            return True, {"uid": acc.get("uid", ""), "name": acc.get("name", ""), "phone": acc.get("phone", "")}
    elif site == "traecn":
        acc = data.get("account") or {}
        if not data.get("authExpired") and (acc.get("uid") or acc.get("name") or data.get("token")):
            return True, {
                "uid": acc.get("uid", ""), "name": acc.get("name", ""),
                "phone": acc.get("phone", ""), "token": data.get("token", ""),
            }
    elif site == "v2free":
        if not data.get("authExpired") and (data.get("email") or data.get("name")):
            return True, {"name": data.get("name") or data.get("email", ""), "email": data.get("email", "")}
    return False, {}


class WebLoginDialog(QDialog):
    """内嵌浏览器登录窗口：轮询 Cookie / 登录态探针，成功后自动关闭。"""

    def __init__(self, site: str, acc_id: str, parent: QWidget | None = None, hint: str = ""):
        super().__init__(parent)
        self.site = site
        self.acc_id = acc_id
        self.result_data: dict | None = None
        self._probing = False
        self._loaded = False
        self._accepted = False
        self._retries = 0
        self._deadline = time.monotonic() + 600.0

        self.setWindowTitle(f"{site_name(site)} - 登录")
        self.resize(1000, 780)
        self.setModal(True)

        root = QVBoxLayout(self)
        root.setContentsMargins(16, 14, 16, 14)
        root.setSpacing(10)

        title = QLabel(f"登录 {site_name(site)}")
        title.setObjectName("pageTitle")
        root.addWidget(title)

        tip = QLabel(hint or _LOGIN_HINTS.get(site, "请完成登录，登录成功后会自动继续"))
        tip.setObjectName("hint")
        tip.setWordWrap(True)
        root.addWidget(tip)

        self.view = QWebEngineView(self)
        self.profile = get_profile(site, acc_id)
        self.view.setPage(QWebEnginePage(self.profile, self.view))
        self.view.setObjectName("webHost")
        root.addWidget(self.view, 1)

        self.status = QLabel("正在加载登录页面...")
        self.status.setObjectName("statusText")
        root.addWidget(self.status)

        row = QHBoxLayout()
        row.addStretch(1)
        self.btn_cancel = QPushButton("取消")
        self.btn_cancel.clicked.connect(self.reject)
        row.addWidget(self.btn_cancel)
        root.addLayout(row)

        self.collector = CookieCollector(self.profile, self)

        self.view.page().loadFinished.connect(self._on_load_finished)
        self.view.page().loadProgress.connect(self._on_progress)
        # 登录地址
        self.view.load(QUrl(SITES[site]["login_url"]))

        self.poll_timer = QTimer(self)
        self.poll_timer.setInterval(2000)
        self.poll_timer.timeout.connect(self._poll)
        self.poll_timer.start()

        # 兜底：个别站点有资源挂起导致 loadFinished 迟迟不来，用 JS 探测文档状态
        self._started_at = time.monotonic()
        self._ready_timer = QTimer(self)
        self._ready_timer.setInterval(3000)
        self._ready_timer.timeout.connect(self._check_page_ready)
        self._ready_timer.start()

    # -- 页面事件 -----------------------------------------------------------
    def _on_progress(self, value: int) -> None:
        if not self._accepted and value < 100 and not self._loaded:
            self.status.setText("正在加载登录页面...")

    def _on_load_finished(self, ok: bool) -> None:
        page = self.view.page()
        url = page.url().toString() if page is not None else ""
        debug_log(f"Dialog[{self.site}]: loadFinished ok={ok} url={url}")
        if self._accepted:
            return
        if not ok and (not url or url == "about:blank"):
            # 初始 about:blank 被正式导航打断时会收到一次 ok=False，忽略
            return
        if ok:
            self._retries = 0
            self._mark_loaded()
            return
        # 真正加载失败（非 about:blank）：自动重试两次，仍失败才提示网络错误
        if getattr(self, "_retries", 0) < 2:
            self._retries = getattr(self, "_retries", 0) + 1
            self.status.setText("页面加载中断，正在重试...")
            QTimer.singleShot(1500, self._reload)
            return
        self._loaded = True
        self._ready_timer.stop()
        self.status.setText("页面加载中断，请检查网络后重试。")

    def _reload(self) -> None:
        if self._accepted or self.view is None:
            return
        debug_log(f"Dialog[{self.site}]: reload {SITES[self.site]['login_url']}")
        self.view.load(QUrl(SITES[self.site]["login_url"]))

    def _mark_loaded(self) -> None:
        self._loaded = True
        self._ready_timer.stop()
        if not self._accepted:
            self.status.setText("请在上方页面完成登录，登录成功后会自动继续")
        self._auto_remember()

    def _auto_remember(self) -> None:
        """自动勾选登录页的「记住我」复选框（V2free 把它藏在 display:none 里）."""
        if self._accepted or self.view is None:
            return

        def on_result(raw) -> None:
            text = str(raw or "")
            if text == "checked":
                if not getattr(self, "_remember_logged", False):
                    self._remember_logged = True
                    debug_log(f"Dialog[{self.site}]: remember_me auto-checked")
            elif text == "unchecked":
                if not getattr(self, "_remember_warned", False):
                    self._remember_warned = True
                    debug_log(f"Dialog[{self.site}]: remember_me still unchecked")
            elif text.startswith("err"):
                debug_log(f"Dialog[{self.site}]: remember_me error {text}")

        try:
            self.view.page().runJavaScript(_REMEMBER_JS, on_result)
        except Exception:
            pass

    def _check_page_ready(self) -> None:
        if self._accepted or self._loaded or self.view is None:
            self._ready_timer.stop()
            return
        if time.monotonic() - self._started_at < 4.0:
            return

        def on_state(raw) -> None:
            if self._accepted or self._loaded or not isinstance(raw, str):
                return
            try:
                state = json.loads(raw)
            except Exception:
                return
            href = str(state.get("href") or "")
            ready = str(state.get("ready") or "")
            if href.startswith(("http://", "https://")) and ready in ("interactive", "complete"):
                debug_log(f"Dialog[{self.site}]: page ready by probe url={href} ready={ready}")
                self._mark_loaded()

        self.view.page().runJavaScript(
            "JSON.stringify({href:location.href,ready:document.readyState})", on_state
        )

    # -- 轮询 ---------------------------------------------------------------
    def _poll(self) -> None:
        if self._accepted:
            return
        if time.monotonic() > self._deadline:
            self.poll_timer.stop()
            self.status.setText("登录页面加载超时，请检查网络后重试。")
            return
        if not self._loaded:
            return
        site = self.site
        if site in COOKIE_SITES:
            marker = COOKIE_SITES[site]
            if marker == "_auth":
                ok = self.collector.has_suffix("_auth") or bool(self.collector.value("1_auth"))
            else:
                ok = bool(self.collector.value(marker))
            if ok:
                data = self._cookie_account()
                self._accept(data)
            return
        # JS 探针站点
        if self._probing or self.view is None:
            return
        self._probing = True
        expr = render(PROBE_TEMPLATES[site], "login")
        self._probe_task = JsTask(self.view, expr, 20000, self)
        self._probe_task.finished.connect(self._on_probe_done)

    def _on_probe_done(self, ok: bool, text: str) -> None:
        self._probing = False
        if self._accepted:
            return
        if not ok:
            return
        try:
            data = json.loads(text)
        except Exception:
            return
        logged, info = _parse_probe(self.site, data)
        if logged:
            self._accept(info)

    def _cookie_account(self) -> dict:
        if self.site == "tieba":
            return {"logged_in": True, "bduss": self.collector.value("BDUSS"), "name": "贴吧账号"}
        if self.site == "pojie52":
            return {"logged_in": True, "name": "吾爱破解账号"}
        if self.site == "nav2345":
            return {"logged_in": True, "name": "2345 账号"}
        return {"logged_in": True}

    # -- 完成 ---------------------------------------------------------------
    def _accept(self, info: dict) -> None:
        if self._accepted:
            return
        self._accepted = True
        self.poll_timer.stop()
        self._ready_timer.stop()
        if getattr(self, "_probe_task", None) is not None:
            self._probe_task.cancel()
        info = dict(info)
        info["id"] = self.acc_id
        info["logged_in"] = True
        info["last_refresh"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        info.pop("auth_expired", None)
        self.result_data = info
        # 保存 Cookie 快照（DPAPI 加密落盘）
        try:
            runtime.vault().save(self.site, self.acc_id, self.collector.snapshot())
        except Exception:
            pass
        # 记录 Cookie 有效期，便于排查登录态能保持多久
        try:
            exp_parts = []
            for name, ck in self.collector.cookies.items():
                try:
                    exp = ck.expirationDate()
                    if exp is not None and exp.isValid():
                        exp_parts.append(f"{name}@{exp.toString('MM-dd HH:mm')}")
                except Exception:
                    continue
            if exp_parts:
                debug_log(f"Dialog[{self.site}]: cookie expiries " + ", ".join(exp_parts[:12]))
            expire_in_raw = self.collector.value("expire_in")
            if expire_in_raw and expire_in_raw.isdigit():
                exp_ts = int(expire_in_raw)
                exp_text = datetime.fromtimestamp(exp_ts).strftime("%Y-%m-%d %H:%M:%S")
                remain_h = (exp_ts - time.time()) / 3600
                debug_log(
                    f"Dialog[{self.site}]: expire_in={exp_text}"
                    f"（约 {remain_h:.1f} 小时后过期，{remain_h / 24:.1f} 天）"
                )
        except Exception:
            pass
        self.status.setText("登录成功，正在保存登录状态...")
        QTimer.singleShot(350, self.accept)

    def reject(self) -> None:  # noqa: D401
        self.poll_timer.stop()
        self._ready_timer.stop()
        super().reject()
