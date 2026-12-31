"""版本检测与在线更新（GitHub Releases）.

流程：
  1. 启动时（或用户点击「检查更新」）后台请求 GitHub 最新 Release，与 APP_VERSION 比较
  2. 新版本时展示更新面板：当前版本 / 最新版本 / 「立即更新」/「查看更新日志」
  3. 「立即更新」→ 下载安装包到 data/updates/（校验大小与 SHA256）→ 写一条批处理，
     延迟数秒等本程序退出 → 静默覆盖安装到原目录 → 自动重新启动程序

打包版（PyInstaller 的 CheckinAssistant.exe）才能原地覆盖更新；
源码运行模式下只能打开 Release 页面手动下载安装包。
"""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from itertools import count
from pathlib import Path
from typing import Callable

import requests
from PySide6.QtCore import QObject, Signal

from . import APP_VERSION, runtime
from .paths import ensure_dir
from .store import launch_pointer_file

REPO = "zhengyang0613/auto-checkin-assistant"
API_RELEASES = f"https://api.github.com/repos/{REPO}/releases"
API_LATEST = f"{API_RELEASES}/latest"
RELEASES_URL = f"https://github.com/{REPO}/releases/latest"
USER_AGENT = f"CheckinAssistant/{APP_VERSION}"
ASSET_RE = re.compile(r"^CheckinAssistant-(v?[0-9][0-9A-Za-z._-]*)-Windows-x64-Setup\.exe$", re.I)

# 此版本开始以 tasks.json 保存计划任务，低于该版本的安装包不能读取。
# 数据格式变更时需要重新评估这个兼容下限。
FIRST_TASK_VERSION = "1.4.0"
STABLE_TAG = re.compile(r"v([0-9]+\.[0-9]+\.[0-9]+)")
SHA256_DIGEST = re.compile(r"sha256:[a-f0-9]{64}", re.IGNORECASE)

# 测试/自检用：把更新源指到本地 HTTP 服务（返回与 GitHub API 同结构的 JSON）
ENV_FEED = "CHECKIN_UPDATE_FEED"


class UpdateError(Exception):
    """更新过程中的可读错误."""


# ---------------------------------------------------------------------------
# 版本比较 / Release 解析
# ---------------------------------------------------------------------------

def parse_version(text: str) -> tuple[int, ...]:
    parts = re.findall(r"\d+", str(text or "").strip().lstrip("vV"))
    return tuple(int(p) for p in parts[:4]) if parts else ()


def is_newer(latest: str, current: str) -> bool:
    a, b = parse_version(latest), parse_version(current)
    if not a or not b:
        return False
    width = max(len(a), len(b))
    a = a + (0,) * (width - len(a))
    b = b + (0,) * (width - len(b))
    return a > b


def parse_release(payload: dict) -> dict:
    """把 GitHub Release JSON 归一成程序内部使用的结构."""
    tag = str(payload.get("tag_name") or payload.get("name") or "").strip()
    version = tag.lstrip("vV")
    chosen: dict = {"asset_name": "", "asset_size": 0, "asset_url": "", "asset_digest": ""}
    for asset in payload.get("assets") or []:
        name = str(asset.get("name") or "")
        if ASSET_RE.match(name):
            chosen = {
                "asset_name": name,
                "asset_size": int(asset.get("size") or 0),
                "asset_url": str(asset.get("browser_download_url") or ""),
                "asset_digest": str(asset.get("digest") or ""),
            }
            break
    return {
        "version": version,
        "tag": tag,
        "name": str(payload.get("name") or tag),
        "notes": str(payload.get("body") or ""),
        "html_url": str(payload.get("html_url") or RELEASES_URL),
        "published_at": str(payload.get("published_at") or ""),
        **chosen,
    }


def _fetch_via_redirect(timeout: float) -> dict:
    """GitHub API 限流时的兜底：跟随 releases/latest 跳转拿 tag，拼出资产地址."""
    resp = requests.get(
        RELEASES_URL, headers={"User-Agent": USER_AGENT}, timeout=timeout, allow_redirects=False
    )
    location = resp.headers.get("Location") or resp.headers.get("location") or ""
    m = re.search(r"/releases/tag/([^/?#]+)", location)
    if not m:
        raise UpdateError("无法获取最新版本信息，请稍后重试")
    tag = m.group(1)
    version = tag.lstrip("vV")
    asset_name = f"CheckinAssistant-V{version}-Windows-x64-Setup.exe"
    return {
        "version": version,
        "tag": tag,
        "name": tag,
        "notes": "",
        "html_url": RELEASES_URL,
        "published_at": "",
        "asset_name": asset_name,
        "asset_size": 0,
        "asset_url": f"https://github.com/{REPO}/releases/download/{tag}/{asset_name}",
        "asset_digest": "",
    }


def fetch_latest_release(timeout: float = 8.0) -> dict:
    """查询最新 Release。优先 GitHub API；被限流时回落到 releases/latest 跳转."""
    feed = os.environ.get(ENV_FEED)
    url = feed or API_LATEST
    headers = {"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT}
    try:
        resp = requests.get(url, headers=headers, timeout=timeout)
    except requests.RequestException as exc:
        raise UpdateError("无法连接更新服务器，请检查网络后重试") from exc
    if resp.status_code == 200:
        try:
            payload = resp.json()
        except ValueError as exc:
            raise UpdateError("更新服务器返回数据异常") from exc
        if isinstance(payload, dict) and (payload.get("tag_name") or payload.get("version")):
            if "tag_name" not in payload and payload.get("version"):
                # 本地自检/假源可直接给简化结构
                payload = {"tag_name": "v" + str(payload["version"]).lstrip("vV"), **payload}
            info = parse_release(payload)
            if info["version"]:
                return info
    if feed:
        raise UpdateError(f"更新源返回异常（HTTP {resp.status_code}）")
    if resp.status_code in (403, 429):
        try:
            return _fetch_via_redirect(timeout)
        except (requests.RequestException, UpdateError) as exc:
            raise UpdateError("检查更新过于频繁或网络受限，请稍后重试") from exc
    if resp.status_code == 404:
        raise UpdateError("尚未发布任何版本")
    raise UpdateError(f"更新服务器返回异常（HTTP {resp.status_code}）")


def rollback_releases(payload: list[dict], current: str) -> list[dict]:
    """仅列出理解现有任务格式、且有可验证官方安装包的历史版本。"""
    releases: dict[str, dict] = {}
    for item in payload:
        if not isinstance(item, dict) or item.get("draft") or item.get("prerelease"):
            continue
        tag = item.get("tag_name", "")
        match = STABLE_TAG.fullmatch(tag) if isinstance(tag, str) else None
        if match is None:
            continue
        version = match[1]
        if not is_newer(current, version) or is_newer(FIRST_TASK_VERSION, version):
            continue

        filename = f"CheckinAssistant-V{version}-Windows-x64-Setup.exe"
        assets = item.get("assets")
        if not isinstance(assets, list):
            continue
        selected = [asset for asset in assets if isinstance(asset, dict) and asset.get("name") == filename]
        if not selected:
            continue
        try:
            info = parse_release({**item, "assets": selected})
        except (ValueError, TypeError):
            continue
        official_url = f"https://github.com/{REPO}/releases/download/{tag}/{filename}"
        if info["asset_url"] == official_url and info["asset_size"] > 0 and SHA256_DIGEST.fullmatch(info["asset_digest"]):
            releases[version] = info
    return sorted(releases.values(), key=lambda info: parse_version(info["version"]), reverse=True)


def fetch_rollback_releases(timeout: float = 10.0) -> list[dict]:
    items: list[dict] = []
    headers = {"Accept": "application/vnd.github+json", "User-Agent": USER_AGENT}
    for page in count(1):
        try:
            response = requests.get(API_RELEASES, params={"per_page": 100, "page": page}, headers=headers, timeout=timeout)
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, list):
                raise ValueError("Expected a list of releases")
            items.extend(payload)
            if not response.links.get("next"):
                return rollback_releases(items, APP_VERSION)
        except (requests.RequestException, ValueError) as exc:
            raise UpdateError("无法读取历史版本，请检查网络后重试") from exc


# ---------------------------------------------------------------------------
# 下载
# ---------------------------------------------------------------------------

def updates_dir() -> Path:
    return ensure_dir(runtime.data_dir() / "updates")


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as fh:
        for block in iter(lambda: fh.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def download_update_asset(
    info: dict,
    progress: Callable[[int, int], None] | None = None,
    cancel_event: threading.Event | None = None,
) -> Path:
    """流式下载安装包到 data/updates/，校验大小与 SHA256，返回文件路径."""
    url = str(info.get("asset_url") or "")
    if not url:
        raise UpdateError("该版本没有可用的 Windows 安装包")
    raw_name = str(info.get("asset_name") or f"CheckinAssistant-V{info.get('version', 'new')}-Windows-x64-Setup.exe")
    name = re.sub(r"[^A-Za-z0-9._-]", "_", raw_name)
    target = updates_dir() / name
    part = target.with_name(target.name + ".part")
    try:
        with requests.get(
            url, stream=True, timeout=(10, 60), headers={"User-Agent": USER_AGENT}
        ) as resp:
            resp.raise_for_status()
            header_total = resp.headers.get("Content-Length")
            total = int(header_total) if header_total and header_total.isdigit() else int(info.get("asset_size") or 0)
            done = 0
            last_emit = 0.0
            with open(part, "wb") as fh:
                for chunk in resp.iter_content(chunk_size=256 * 1024):
                    if cancel_event is not None and cancel_event.is_set():
                        raise UpdateError("已取消下载")
                    if not chunk:
                        continue
                    fh.write(chunk)
                    done += len(chunk)
                    now = time.monotonic()
                    if progress is not None and (now - last_emit >= 0.15 or done == total):
                        last_emit = now
                        progress(done, total)
            if progress is not None:
                progress(done, max(total, done))
        expected = int(info.get("asset_size") or 0)
        if expected and done != expected:
            raise UpdateError(f"下载不完整（{done}/{expected} 字节），请重试")
        digest = str(info.get("asset_digest") or "")
        if digest.lower().startswith("sha256:"):
            if _sha256_file(part).lower() != digest.split(":", 1)[1].strip().lower():
                raise UpdateError("安装包校验失败（SHA256 不匹配），请重试")
        for old in updates_dir().glob("CheckinAssistant-*Setup.exe"):
            if old != target:
                try:
                    old.unlink()
                except OSError:
                    pass
        part.replace(target)
        return target
    except UpdateError:
        try:
            part.unlink()
        except OSError:
            pass
        raise
    except requests.RequestException as exc:
        try:
            part.unlink()
        except OSError:
            pass
        raise UpdateError("下载安装包失败，请检查网络后重试") from exc


# ---------------------------------------------------------------------------
# 原地安装并重启
# ---------------------------------------------------------------------------

def is_frozen() -> bool:
    return bool(getattr(sys, "frozen", False))


def current_install_dir() -> Path | None:
    if not is_frozen():
        return None
    return Path(sys.executable).resolve().parent


def current_executable() -> str | None:
    if not is_frozen():
        return None
    return str(Path(sys.executable).resolve())


def backup_rollback_data(target_version: str) -> Path:
    """备份结构化数据；浏览器 Profile 继续使用原位置。"""
    data_dir = runtime.data_dir()
    parent = ensure_dir(data_dir / "rollback-backups")
    backup_dir = Path(tempfile.mkdtemp(prefix=f"v{APP_VERSION}-to-v{target_version}-", dir=parent))
    sources = [data_dir / name for name in ("config.ini", "accounts.json", "cookies.dat", "tasks.json", "run_history.json")]
    for source in (*sources, launch_pointer_file()):
        if source.is_file():
            shutil.copy2(source, backup_dir / source.name)
    return backup_dir


def build_apply_script(installer: Path, install_dir: Path, exe: str, log_file: Path | None = None) -> str:
    """等待程序退出，覆盖安装，然后重新打开原路径。"""
    def literal(path: str | Path) -> str:
        return str(path).replace("%", "%%")

    setup = literal(installer)
    log_arg = f' /LOG="{literal(log_file)}"' if log_file is not None else ""
    return "\r\n".join((
        "@echo off",
        "setlocal DisableDelayedExpansion",
        "chcp 65001 >nul",
        "ping -n 5 127.0.0.1 >nul",
        f'start "" /wait "{setup}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART'
        f' /DIR="{literal(install_dir)}"{log_arg}',
        'set "install_result=%errorlevel%"',
        f'if "%install_result%"=="0" del /f /q "{setup}" >nul 2>nul',
        f'start "" "{literal(exe)}"',
        'exit /b %install_result%',
        "",
    ))


def apply_update_and_restart(
    installer: str | Path, rollback: dict | None = None
) -> tuple[bool, str]:
    """拉起批处理：等待本程序退出后静默覆盖安装，并重新启动新版本."""
    installer_path = Path(installer)
    if not installer_path.is_file():
        return False, "未找到已下载的安装包，请重新下载"
    if os.name != "nt":
        return False, "仅支持 Windows 平台在线更新"
    install_dir = current_install_dir()
    exe = current_executable()
    if not install_dir or not exe:
        return False, "当前为源码运行模式，无法原地覆盖更新，请下载安装包手动安装"
    if not exe.lower().endswith("checkinassistant.exe"):
        return False, "当前运行的不是打包安装版程序，无法自动覆盖更新"
    if rollback is not None:
        try:
            if (
                installer_path.stat().st_size != rollback["asset_size"]
                or "sha256:" + _sha256_file(installer_path) != rollback["asset_digest"].lower()
            ):
                return False, "回退安装包校验失败，请重新下载"
            backup_rollback_data(rollback["version"])
        except OSError:
            return False, "未能校验安装包或备份账号、任务和配置，当前版本未更改"

    script_path = updates_dir() / "apply_update.bat"
    log_file = updates_dir() / "apply_update.log"
    content = build_apply_script(installer_path, install_dir, exe, log_file)
    try:
        script_path.write_text(content, encoding="utf-8", newline="")
    except Exception as exc:  # noqa: BLE001
        return False, f"无法写入更新脚本：{exc}"
    try:
        subprocess.Popen(
            ["cmd.exe", "/d", "/v:off", "/c", script_path.name],
            cwd=str(script_path.parent),
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            close_fds=True,
        )
    except Exception as exc:  # noqa: BLE001
        return False, f"无法启动更新脚本：{exc}"
    return True, ""


# ---------------------------------------------------------------------------
# 更新状态管理（后台线程检查 / 下载）
# ---------------------------------------------------------------------------

class UpdateManager(QObject):
    """全局更新状态：检查、下载、安装都由它统一管理，界面只读状态."""

    state_changed = Signal()
    download_finished = Signal(bool, str)  # ok, 安装包路径或错误信息
    _check_done = Signal(bool, object, str)
    _history_done = Signal(object, str)
    _download_done = Signal(bool, str)
    _progress = Signal(int, int)

    def __init__(self, parent: QObject | None = None):
        super().__init__(parent)
        self.info: dict | None = None
        self.error: str = ""
        self.checked_at: float = 0.0
        self.checked = False
        self.checking = False
        self.downloading = False
        self.done_bytes = 0
        self.total_bytes = 0
        self.installer: str = ""
        self.history: list[dict] | None = None
        self.loading_history = False
        self.history_error = ""
        self.rollback_error = ""
        self.rollback_version = ""
        self.rollback_installer = ""
        self._downloading_rollback = False
        self._cancel_event = threading.Event()
        self._check_done.connect(self._on_check_done)
        self._history_done.connect(self._on_history_done)
        self._download_done.connect(self._on_download_done)
        self._progress.connect(self._on_progress)

    # -- 状态查询 -----------------------------------------------------------
    def current_version(self) -> str:
        return APP_VERSION

    def available(self) -> bool:
        return bool(
            self.info and self.checked and is_newer(str(self.info.get("version") or ""), APP_VERSION)
        )

    def latest_version(self) -> str:
        return str((self.info or {}).get("version") or "")

    # -- 检查更新 -----------------------------------------------------------
    def check(self) -> None:
        if self.checking or self.downloading:
            return
        self.checking = True
        self.error = ""
        self.state_changed.emit()
        threading.Thread(target=self._run_check, daemon=True).start()

    def _run_check(self) -> None:
        try:
            info = fetch_latest_release()
            self._check_done.emit(True, info, "")
        except Exception as exc:  # noqa: BLE001
            self._check_done.emit(False, None, str(exc) or "检查更新失败")

    def _on_check_done(self, ok: bool, info, error: str) -> None:
        self.checking = False
        self.checked = True
        self.checked_at = time.time()
        if ok and isinstance(info, dict):
            previous = self.info or {}
            asset_keys = ("version", "asset_url", "asset_digest")
            if any(previous.get(key) != info.get(key) for key in asset_keys):
                self.installer = ""
            self.info = info
            self.error = ""
        else:
            self.error = error or "检查更新失败"
        self.state_changed.emit()

    def load_history(self) -> None:
        if self.loading_history:
            return
        self.loading_history = True
        self.history_error = ""
        self.state_changed.emit()
        threading.Thread(target=self._run_history, daemon=True).start()

    def _run_history(self) -> None:
        try:
            self._history_done.emit(fetch_rollback_releases(), "")
        except UpdateError as exc:
            self._history_done.emit(None, str(exc))

    def _on_history_done(self, releases, error: str) -> None:
        self.loading_history = False
        self.history = releases
        self.history_error = error
        self.state_changed.emit()

    def rollback_release(self, version: str) -> dict | None:
        return next((info for info in self.history or () if info["version"] == version), None)

    # -- 下载安装包 ---------------------------------------------------------
    def start_download(self) -> bool:
        if self.available() and self.info:
            return self._start_download(self.info)
        return False

    def start_rollback(self, version: str) -> bool:
        info = self.rollback_release(version)
        return self._start_download(info, rollback=True) if info else False

    def _start_download(self, release: dict, rollback: bool = False) -> bool:
        if self.checking or self.downloading:
            return False
        info = dict(release)
        self.downloading = True
        self._downloading_rollback = rollback
        if rollback:
            self.rollback_version = info["version"]
            self.rollback_installer = ""
            self.rollback_error = ""
        else:
            self.error = ""
            self.installer = ""
        self.done_bytes = 0
        self.total_bytes = int(info.get("asset_size") or 0)
        self._cancel_event = threading.Event()
        self.state_changed.emit()
        threading.Thread(target=self._run_download, args=(info,), daemon=True).start()
        return True

    def cancel_download(self) -> None:
        self._cancel_event.set()

    def _run_download(self, info: dict) -> None:
        def on_progress(done: int, total: int) -> None:
            self._progress.emit(done, total)

        try:
            path = download_update_asset(info, on_progress, self._cancel_event)
            self._download_done.emit(True, str(path))
        except Exception as exc:  # noqa: BLE001
            self._download_done.emit(False, str(exc) or "下载失败")

    def _on_progress(self, done: int, total: int) -> None:
        self.done_bytes = done
        if total:
            self.total_bytes = total
        self.state_changed.emit()

    def _on_download_done(self, ok: bool, payload: str) -> None:
        self.downloading = False
        if self._downloading_rollback:
            if ok:
                self.rollback_installer = payload
                self.rollback_error = ""
            else:
                self.rollback_error = payload or "下载失败"
        elif ok:
            self.installer = payload
            self.error = ""
        else:
            self.error = payload or "下载失败"
        self._downloading_rollback = False
        self.state_changed.emit()
        self.download_finished.emit(ok, payload)
