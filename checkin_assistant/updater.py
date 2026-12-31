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
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Callable

import requests
from PySide6.QtCore import QObject, Qt, QTimer, QUrl, Signal
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QDialog, QFrame, QHBoxLayout, QLabel, QProgressBar, QPushButton,
    QVBoxLayout, QWidget,
)

from . import APP_DISPLAY_NAME, APP_VERSION, runtime
from .paths import ensure_dir

REPO = "zhengyang0613/auto-checkin-assistant"
API_LATEST = f"https://api.github.com/repos/{REPO}/releases/latest"
RELEASES_URL = f"https://github.com/{REPO}/releases/latest"
USER_AGENT = f"CheckinAssistant/{APP_VERSION}"
ASSET_RE = re.compile(r"^CheckinAssistant-(v?[0-9][0-9A-Za-z._-]*)-Windows-x64-Setup\.exe$", re.I)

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
        if target.exists():
            target.unlink()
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


def build_apply_script(installer: Path, install_dir: Path, exe: str, log_file: Path | None = None) -> str:
    """生成「等程序退出 → 静默覆盖安装 → 清理安装包 → 重启程序」的批处理内容."""
    log_arg = f' /LOG="{log_file}"' if log_file is not None else ""
    return (
        "@echo off\r\n"
        "ping -n 5 127.0.0.1 >nul\r\n"
        f'start "" /wait "{installer}" /VERYSILENT /SUPPRESSMSGBOXES /NORESTART'
        f' /DIR="{install_dir}"{log_arg}\r\n'
        f'del /f /q "{installer}" >nul 2>nul\r\n'
        f'start "" "{exe}"\r\n'
        "exit /b 0\r\n"
    )


def apply_update_and_restart(installer: str | Path) -> tuple[bool, str]:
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
    script_path = updates_dir() / "apply_update.bat"
    log_file = updates_dir() / "apply_update.log"
    content = build_apply_script(installer_path, install_dir, exe, log_file)
    try:
        encoding = "mbcs" if os.name == "nt" else "utf-8"
        with open(script_path, "w", encoding=encoding, errors="replace", newline="") as fh:
            fh.write(content)
    except Exception as exc:  # noqa: BLE001
        return False, f"无法写入更新脚本：{exc}"
    try:
        subprocess.Popen(
            ["cmd.exe", "/c", str(script_path)],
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
        self._cancel_event = threading.Event()
        self._check_done.connect(self._on_check_done)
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
        if self.checking:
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
            self.info = info
            self.error = ""
            # 换了新版本信息，之前下载的旧安装包不再适用
            if self.installer and not os.path.isfile(self.installer):
                self.installer = ""
        else:
            self.error = error or "检查更新失败"
        self.state_changed.emit()

    # -- 下载安装包 ---------------------------------------------------------
    def start_download(self) -> None:
        if self.downloading or not self.available() or not self.info:
            return
        info = dict(self.info)
        self.downloading = True
        self.error = ""
        self.installer = ""
        self.done_bytes = 0
        self.total_bytes = int(info.get("asset_size") or 0)
        self._cancel_event = threading.Event()
        self.state_changed.emit()
        threading.Thread(target=self._run_download, args=(info,), daemon=True).start()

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
        if ok:
            self.installer = payload
            self.error = ""
        else:
            self.error = payload or "下载失败"
        self.state_changed.emit()
        self.download_finished.emit(ok, payload)


# ---------------------------------------------------------------------------
# 更新面板
# ---------------------------------------------------------------------------

def _fmt_size(num: float) -> str:
    if num >= 1048576:
        return f"{num / 1048576:.1f} MB"
    if num >= 1024:
        return f"{num / 1024:.0f} KB"
    return f"{int(num)} B"


_UPDATE_QSS = """
QDialog#updateDialog { background: #FFFFFF; }
QLabel#updateTitle { font-size: 16px; font-weight: 700; color: #1F2937; }
QPushButton#updateRefresh {
    border: none; background: transparent; color: #6B7280; font-size: 13px;
    padding: 4px 8px; border-radius: 6px;
}
QPushButton#updateRefresh:hover { background: #F3F6FB; color: #2563EB; }
QPushButton#updateRefresh:disabled { color: #C3CAD6; }
QFrame#updateDivider { background: #EDF1F7; border: none; max-height: 1px; }
QLabel#updateCurrent { font-size: 34px; font-weight: 700; color: #1F2937; }
QLabel#updateLatest { font-size: 13px; color: #6B7280; }
QFrame#updateBanner { background: #FFF7E6; border: 1px solid #FADB9B; border-radius: 10px; }
QLabel#updateBannerTitle { font-size: 15px; font-weight: 700; color: #D97706; }
QLabel#updateBannerSub { font-size: 12px; color: #B45309; }
QLabel#updateBannerIcon {
    background: #FDE9BE; color: #D97706; border-radius: 16px;
    min-width: 32px; max-width: 32px; min-height: 32px; max-height: 32px;
    font-size: 18px; font-weight: 700;
}
QLabel#updateNotes { font-size: 12px; color: #8A6A2F; }
QPushButton#updateAction {
    background: #2563EB; border: 1px solid #2563EB; color: #FFFFFF;
    border-radius: 10px; padding: 11px 16px; font-size: 16px; font-weight: 700;
}
QPushButton#updateAction:hover { background: #1D4ED8; border-color: #1D4ED8; }
QPushButton#updateAction:pressed { background: #1E40AF; }
QPushButton#updateAction:disabled { background: #C5D4F6; border-color: #C5D4F6; color: #FFFFFF; }
QPushButton#updateAction[state="idle"]:disabled { background: #EEF1F6; border-color: #E2E6EC; color: #9AA3B2; }
QPushButton#updateLink {
    border: none; background: transparent; color: #4B5563; font-size: 13px; padding: 4px;
}
QPushButton#updateLink:hover { color: #2563EB; }
QPushButton#updateLink:disabled { color: #C3CAD6; }
QLabel#updateStatus { font-size: 13px; color: #6B7280; }
QLabel#updateStatus[error="true"] { color: #DC2626; }
QProgressBar#updateProgress {
    border: none; background: #E5EAF2; border-radius: 5px;
    min-height: 10px; max-height: 10px;
}
QProgressBar#updateProgress::chunk { background: #2563EB; border-radius: 5px; }
"""


def _first_lines(text: str, max_lines: int = 4, max_chars: int = 240) -> str:
    lines = [ln.strip() for ln in (text or "").replace("\r", "").split("\n") if ln.strip()]
    out = "\n".join(lines[:max_lines])
    if len(out) > max_chars:
        out = out[:max_chars].rstrip() + " …"
    return out


class UpdateDialog(QDialog):
    """「当前版本 / 最新版本 / 立即更新 / 查看更新日志」面板."""

    def __init__(self, manager: UpdateManager, parent: QWidget | None = None):
        super().__init__(parent)
        self.manager = manager
        self._installing = False
        self._seen_progress = -1

        self.setObjectName("updateDialog")
        self.setWindowTitle(f"检查更新 - {APP_DISPLAY_NAME}")
        self.setModal(False)
        self.setFixedWidth(380)
        self.setStyleSheet(_UPDATE_QSS)

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 16, 22, 18)
        root.setSpacing(10)

        head = QHBoxLayout()
        head.setSpacing(6)
        title = QLabel("当前版本")
        title.setObjectName("updateTitle")
        head.addWidget(title)
        head.addStretch(1)
        self.btn_refresh = QPushButton("刷新")
        self.btn_refresh.setObjectName("updateRefresh")
        self.btn_refresh.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_refresh.setToolTip("重新检查最新版本")
        self.btn_refresh.clicked.connect(self._on_refresh)
        head.addWidget(self.btn_refresh)
        root.addLayout(head)

        divider = QFrame()
        divider.setObjectName("updateDivider")
        divider.setFixedHeight(1)
        root.addWidget(divider)

        self.lbl_current = QLabel(f"v{APP_VERSION}")
        self.lbl_current.setObjectName("updateCurrent")
        self.lbl_current.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.lbl_current)

        self.lbl_latest = QLabel("正在检查最新版本...")
        self.lbl_latest.setObjectName("updateLatest")
        self.lbl_latest.setAlignment(Qt.AlignmentFlag.AlignCenter)
        root.addWidget(self.lbl_latest)

        # 新版本提示卡片
        self.banner = QFrame()
        self.banner.setObjectName("updateBanner")
        b_lay = QVBoxLayout(self.banner)
        b_lay.setContentsMargins(14, 12, 14, 12)
        b_lay.setSpacing(8)
        b_top = QHBoxLayout()
        b_top.setSpacing(10)
        self.lbl_banner_icon = QLabel("↓")
        self.lbl_banner_icon.setObjectName("updateBannerIcon")
        self.lbl_banner_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        b_top.addWidget(self.lbl_banner_icon)
        b_text = QVBoxLayout()
        b_text.setSpacing(2)
        self.lbl_banner_title = QLabel("有新版本可用！")
        self.lbl_banner_title.setObjectName("updateBannerTitle")
        self.lbl_banner_sub = QLabel("")
        self.lbl_banner_sub.setObjectName("updateBannerSub")
        self.lbl_banner_sub.setWordWrap(True)
        b_text.addWidget(self.lbl_banner_title)
        b_text.addWidget(self.lbl_banner_sub)
        b_top.addLayout(b_text, 1)
        b_lay.addLayout(b_top)
        self.lbl_notes = QLabel("")
        self.lbl_notes.setObjectName("updateNotes")
        self.lbl_notes.setWordWrap(True)
        self.lbl_notes.setTextFormat(Qt.TextFormat.PlainText)
        b_lay.addWidget(self.lbl_notes)
        self.banner.setVisible(False)
        root.addWidget(self.banner)

        self.progress = QProgressBar()
        self.progress.setObjectName("updateProgress")
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 100)
        self.progress.setValue(0)
        self.progress.setVisible(False)
        root.addWidget(self.progress)

        self.btn_action = QPushButton("正在检查更新...")
        self.btn_action.setObjectName("updateAction")
        self.btn_action.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_action.setMinimumHeight(44)
        self.btn_action.clicked.connect(self._on_action)
        root.addWidget(self.btn_action)

        self.btn_cancel = QPushButton("取消下载")
        self.btn_cancel.setObjectName("updateLink")
        self.btn_cancel.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_cancel.setVisible(False)
        self.btn_cancel.clicked.connect(self._on_cancel_download)
        root.addWidget(self.btn_cancel, 0, Qt.AlignmentFlag.AlignHCenter)

        self.btn_notes = QPushButton("查看更新日志 ↗")
        self.btn_notes.setObjectName("updateLink")
        self.btn_notes.setCursor(Qt.CursorShape.PointingHandCursor)
        self.btn_notes.clicked.connect(self._open_release_notes)
        root.addWidget(self.btn_notes, 0, Qt.AlignmentFlag.AlignHCenter)

        self.status = QLabel("")
        self.status.setObjectName("updateStatus")
        self.status.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status.setWordWrap(True)
        root.addWidget(self.status)

        self.manager.state_changed.connect(self.refresh)
        self.manager.download_finished.connect(self._on_download_finished)
        self.refresh()

    # -- 外部入口 -----------------------------------------------------------
    def show_and_check(self) -> None:
        self.center_on_parent()
        self.show()
        self.raise_()
        self.activateWindow()
        if not self.manager.checking and not self.manager.checked:
            self.manager.check()
        elif self.manager.error and not self.manager.downloading:
            # 之前检查失败，打开时自动重试一次
            self.manager.check()

    def center_on_parent(self) -> None:
        parent = self.parentWidget()
        if parent is None:
            return
        geo = parent.frameGeometry()
        self.adjustSize()
        size = self.sizeHint()
        self.move(geo.center().x() - size.width() // 2, geo.center().y() - size.height() // 2 - 20)

    # -- 交互 ---------------------------------------------------------------
    def _on_refresh(self) -> None:
        if self.manager.downloading:
            return
        self.manager.check()

    def _on_action(self) -> None:
        m = self.manager
        if self._installing or m.checking or m.downloading:
            return
        if not m.checked or m.error:
            m.check()
            return
        if not m.available():
            return
        if not is_frozen():
            # 源码运行模式：无法原地覆盖，打开发布页手动下载
            self._open_release_notes()
            return
        if m.installer and os.path.isfile(m.installer):
            self._install(m.installer)
            return
        m.start_download()

    def _on_cancel_download(self) -> None:
        if self.manager.downloading:
            self.manager.cancel_download()

    def _open_release_notes(self) -> None:
        url = str((self.manager.info or {}).get("html_url") or RELEASES_URL)
        QDesktopServices.openUrl(QUrl(url))

    def _on_download_finished(self, ok: bool, payload: str) -> None:
        if ok and os.path.isfile(payload) and self.isVisible():
            # 下载完成立即安装并重启（用户点了「立即更新」的完整流程）
            QTimer.singleShot(250, lambda: self._install(payload))

    def _install(self, installer_path: str) -> None:
        if self._installing:
            return
        ok, msg = apply_update_and_restart(installer_path)
        if not ok:
            self.manager.error = msg
            self.refresh()
            return
        self._installing = True
        self.status.setProperty("error", "false")
        self.status.setText("下载完成，正在退出并安装更新，程序会自动重启...")
        self.btn_action.setEnabled(False)
        self.btn_action.setText("正在安装更新...")
        self.btn_refresh.setEnabled(False)
        self.btn_cancel.setVisible(False)
        QTimer.singleShot(900, self._quit_app)

    def _quit_app(self) -> None:
        parent = self.manager.parent()
        if parent is not None and hasattr(parent, "quit_application"):
            parent.quit_application()
        else:
            QApplication.quit()

    # -- 状态刷新 -----------------------------------------------------------
    def _set_status(self, text: str, error: bool = False) -> None:
        self.status.setText(text)
        self.status.setProperty("error", "true" if error else "false")
        self.status.style().unpolish(self.status)
        self.status.style().polish(self.status)

    def _set_action(self, text: str, enabled: bool, primary: bool = True) -> None:
        self.btn_action.setText(text)
        self.btn_action.setEnabled(enabled)
        self.btn_action.setProperty("state", "active" if primary else "idle")
        self.btn_action.style().unpolish(self.btn_action)
        self.btn_action.style().polish(self.btn_action)

    def refresh(self) -> None:
        m = self.manager
        if self._installing:
            return

        # 状态机：下载中 > 已下载待安装 > 新版本可更新 > 已是最新 / 检查中 / 出错
        if m.downloading:
            done, total = m.done_bytes, m.total_bytes
            pct = int(done * 100 / total) if total else 0
            self.progress.setVisible(True)
            if total:
                self.progress.setRange(0, 100)
                self.progress.setValue(max(0, min(100, pct)))
            else:
                self.progress.setRange(0, 0)
            self.banner.setVisible(False)
            self.lbl_latest.setText(f"最新版本：v{m.latest_version()}")
            self._set_action(f"正在下载 {pct}%" if total else "正在下载...", False)
            self.btn_cancel.setVisible(True)
            self.btn_refresh.setEnabled(False)
            size_txt = f"{_fmt_size(done)} / {_fmt_size(total)}" if total else _fmt_size(done)
            self._set_status(f"正在下载安装包（{size_txt}），请稍候...")
            return

        self.progress.setVisible(False)
        self.btn_cancel.setVisible(False)
        self.btn_refresh.setEnabled(not m.checking)

        if m.checking:
            self.banner.setVisible(False)
            self.lbl_latest.setText("最新版本：检查中...")
            self._set_action("正在检查更新...", False, primary=False)
            self._set_status("正在检查最新版本...")
            return

        if m.error and not m.available():
            self.banner.setVisible(False)
            if m.info:
                self.lbl_latest.setText(f"最新版本：v{m.latest_version()}")
            else:
                self.lbl_latest.setText("最新版本：未知")
            self._set_action("重试检查", True)
            self._set_status(m.error, error=True)
            return

        if m.available() and m.info:
            latest = m.latest_version()
            self.lbl_latest.setText(f"最新版本：v{latest}")
            self.banner.setVisible(True)
            self.lbl_banner_title.setText("有新版本可用！")
            sub = f"v{latest}"
            published = str(m.info.get("published_at") or "")[:10]
            if published:
                sub += f"  ·  {published} 发布"
            if m.info.get("asset_size"):
                sub += f"  ·  {_fmt_size(float(m.info['asset_size']))}"
            self.lbl_banner_sub.setText(sub)
            notes = _first_lines(str(m.info.get("notes") or ""))
            self.lbl_notes.setText(notes)
            self.lbl_notes.setVisible(bool(notes))
            self.btn_notes.setText("查看更新日志 ↗")
            self.btn_notes.setEnabled(True)
            if m.installer and os.path.isfile(m.installer) and is_frozen():
                self._set_action("立即安装更新", True)
                self._set_status("安装包已下载就绪，点击后程序会退出、静默覆盖安装并自动重启。")
            elif is_frozen():
                self._set_action("立即更新", True)
                if m.error:
                    self._set_status(m.error, error=True)
                else:
                    self._set_status("点击「立即更新」下载安装包并自动覆盖当前版本。")
            else:
                self._set_action("打开发布页下载", True)
                self._set_status("当前为源码运行模式，无法原地覆盖更新，点击将打开发布页下载安装包。")
            return

        # 已是最新版本
        self.banner.setVisible(False)
        if m.info:
            self.lbl_latest.setText(f"最新版本：v{m.latest_version()}")
            self._set_action("已是最新版本", False, primary=False)
            self._set_status("当前已是最新版本")
            self.btn_notes.setEnabled(True)
        else:
            self.lbl_latest.setText("最新版本：未知")
            self._set_action("重试检查", True)
            self._set_status("尚未检查更新")

    def reject(self) -> None:  # noqa: D401
        if self.manager.downloading:
            self.manager.cancel_download()
        super().reject()
