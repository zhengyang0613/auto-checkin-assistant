"""配置、账号与凭据存储（DPAPI 加密）。

文件布局（数据目录内）：
  config.ini     主配置（常规开关 + 各站点定时）
  accounts.json  账号列表与签到状态
  cookies.dat    Cookie 快照（Windows DPAPI 加密）
  profiles/      每个账号独立的浏览器 Profile（登录态持久化）
"""

from __future__ import annotations

import base64
import configparser
import ctypes
import ctypes.wintypes as wt
import json
import os
import shutil
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from . import APP_NAME
from .paths import app_root, default_data_dir

# ---------------------------------------------------------------------------
# Windows DPAPI（与原程序一致：登录凭据使用 Windows DPAPI 加密）
# ---------------------------------------------------------------------------

_IS_WINDOWS = os.name == "nt"
_DPAPI_ENTROPY = b"CheckinAssistant"


class _DataBlob(ctypes.Structure):
    _fields_ = [("cbData", wt.DWORD), ("pbData", ctypes.POINTER(ctypes.c_char))]


def _dpapi(data: bytes, protect: bool) -> bytes:
    if not _IS_WINDOWS:
        return b"PLAIN:" + data
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    buf = ctypes.create_string_buffer(data, len(data))
    in_blob = _DataBlob(len(data), ctypes.cast(buf, ctypes.POINTER(ctypes.c_char)))
    entropy_buf = ctypes.create_string_buffer(_DPAPI_ENTROPY, len(_DPAPI_ENTROPY))
    entropy = _DataBlob(len(_DPAPI_ENTROPY), ctypes.cast(entropy_buf, ctypes.POINTER(ctypes.c_char)))
    out_blob = _DataBlob()
    fn = crypt32.CryptProtectData if protect else crypt32.CryptUnprotectData
    ok = fn(ctypes.byref(in_blob), None, ctypes.byref(entropy), None, None, 0x1, ctypes.byref(out_blob))
    if not ok:
        raise OSError("DPAPI 调用失败")
    try:
        result = ctypes.string_at(out_blob.pbData, out_blob.cbData)
    finally:
        kernel32.LocalFree(out_blob.pbData)
    return result


def dpapi_protect(data: bytes) -> bytes:
    try:
        return b"DPAPI:" + _dpapi(data, True)
    except Exception:
        return b"B64:" + base64.b64encode(data)


def dpapi_unprotect(data: bytes) -> bytes:
    if data.startswith(b"DPAPI:"):
        return _dpapi(data[6:], False)
    if data.startswith(b"B64:"):
        return base64.b64decode(data[4:])
    if data.startswith(b"PLAIN:"):
        return data[6:]
    return data


def _atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


# ---------------------------------------------------------------------------
# 启动指针：app_root/CheckinAssistant.ini 记录 dataDir
# ---------------------------------------------------------------------------

def launch_pointer_file() -> Path:
    return app_root() / "CheckinAssistant.ini"


def resolve_data_dir() -> Path:
    pointer = launch_pointer_file()
    if pointer.exists():
        cp = configparser.ConfigParser()
        try:
            cp.read(pointer, encoding="utf-8")
            value = cp.get("general", "dataDir", fallback="").strip()
            if value:
                return Path(value)
        except Exception:
            pass
    return default_data_dir()


def write_launch_pointer(data_dir: Path) -> None:
    cp = configparser.ConfigParser()
    cp["general"] = {"dataDir": str(data_dir)}
    pointer = launch_pointer_file()
    pointer.parent.mkdir(parents=True, exist_ok=True)
    with open(pointer, "w", encoding="utf-8") as fh:
        cp.write(fh)


# ---------------------------------------------------------------------------
# 设置
# ---------------------------------------------------------------------------

DEFAULTS: dict[str, Any] = {
    "data_dir": "",
    "start_page": "workbuddy",
    "auto_start": "0",
    "minimize_to_tray": "0",
    "close_to_tray": "1",
    "auto_query_on_open": "0",
    "tray_login_alert": "1",
    "request_timeout": "20",
    "auto_sign_on_start": "0",
    "auto_retry": "1",
    "check_update_on_start": "1",
    "theme": "light",
}

BOOL_KEYS = {
    "auto_start", "minimize_to_tray", "close_to_tray", "auto_query_on_open",
    "tray_login_alert", "auto_sign_on_start", "auto_retry", "check_update_on_start",
}


class Settings:
    def __init__(self, data_dir: Path | None = None, write_pointer: bool = True):
        self.data_dir = Path(data_dir) if data_dir else resolve_data_dir()
        self.path = self.data_dir / "config.ini"
        self._write_pointer = write_pointer
        self._cp = configparser.ConfigParser()
        self._cp.optionxform = str  # 保留键名大小写
        self.load()

    # -- 基础读写 ---------------------------------------------------------
    def load(self) -> None:
        self._cp.clear()
        self._cp.add_section("general")
        self._cp.add_section("schedule")
        self._cp.add_section("state")
        if self.path.exists():
            try:
                self._cp.read(self.path, encoding="utf-8")
            except Exception:
                pass
        for section in ("general", "schedule", "state"):
            if not self._cp.has_section(section):
                self._cp.add_section(section)
        for key, value in DEFAULTS.items():
            if key == "data_dir":
                continue
            if not self._cp.has_option("general", key):
                self._cp.set("general", key, value)
        if not self._cp.get("general", "data_dir", fallback=""):
            self._cp.set("general", "data_dir", str(self.data_dir))

    def save(self) -> None:
        self._cp.set("general", "data_dir", str(self.data_dir))
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as fh:
            self._cp.write(fh)
        if self._write_pointer:
            try:
                write_launch_pointer(self.data_dir)
            except Exception:
                pass

    def get(self, key: str, default: Any = None) -> str:
        if self._cp.has_option("general", key):
            return self._cp.get("general", key)
        return DEFAULTS.get(key, default)

    def get_bool(self, key: str) -> bool:
        return str(self.get(key, "0")).strip().lower() in ("1", "true", "yes", "on")

    def get_int(self, key: str, default: int = 0) -> int:
        try:
            return int(float(self.get(key, str(default))))
        except Exception:
            return default

    def set(self, key: str, value: Any, save: bool = True) -> None:
        if isinstance(value, bool):
            value = "1" if value else "0"
        self._cp.set("general", key, str(value))
        if save:
            self.save()

    def timeout_sec(self) -> int:
        value = self.get_int("request_timeout", 20)
        return max(5, min(60, value))

    # -- 每日定时 ---------------------------------------------------------
    def schedule(self, site: str) -> tuple[bool, str]:
        enabled = self._cp.get("schedule", f"{site}_enabled", fallback="0") in ("1", "true", "True")
        t = self._cp.get("schedule", f"{site}_time", fallback="08:00")
        return enabled, t

    def set_schedule(self, site: str, enabled: bool, time_text: str) -> None:
        self._cp.set("schedule", f"{site}_enabled", "1" if enabled else "0")
        self._cp.set("schedule", f"{site}_time", time_text)
        self.save()

    def last_run(self, site: str) -> str:
        return self._cp.get("state", f"{site}_last_run", fallback="")

    def set_last_run(self, site: str, date_text: str) -> None:
        self._cp.set("state", f"{site}_last_run", date_text)
        self.save()

    def get_state(self, key: str, default: str = "") -> str:
        return self._cp.get("state", key, fallback=default)

    def set_state(self, key: str, value: str) -> None:
        self._cp.set("state", key, value)
        self.save()

    # -- 数据目录迁移 -----------------------------------------------------
    def migrate_data_dir(self, new_dir: Path) -> tuple[bool, str]:
        new_dir = Path(new_dir)
        old_dir = self.data_dir
        try:
            new_dir = new_dir.resolve()
        except Exception:
            pass
        if new_dir == old_dir.resolve():
            return True, "数据目录未变化"
        if new_dir.exists() and any(new_dir.iterdir()):
            return False, f"目标目录中存在同名文件，已取消迁移：{new_dir}"
        try:
            new_dir.mkdir(parents=True, exist_ok=True)
            shutil.copytree(old_dir, new_dir, dirs_exist_ok=True)
        except Exception as exc:  # noqa: BLE001
            return False, f"无法创建迁移子目录：{exc}"
        self.data_dir = new_dir
        self.path = new_dir / "config.ini"
        self.save()
        return True, str(new_dir)


# ---------------------------------------------------------------------------
# 账号与状态存储
# ---------------------------------------------------------------------------

def new_account_id() -> str:
    return uuid.uuid4().hex[:12]


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def today_text() -> str:
    return datetime.now().strftime("%Y-%m-%d")


class AccountStore:
    def __init__(self, data_dir: Path):
        self.path = Path(data_dir) / "accounts.json"
        self._data: dict[str, list[dict]] = {}
        self.load()

    def load(self) -> None:
        self._data = {}
        if self.path.exists():
            try:
                raw = json.loads(self.path.read_text(encoding="utf-8"))
                sites = raw.get("sites", {}) if isinstance(raw, dict) else {}
                if isinstance(sites, dict):
                    for site, accounts in sites.items():
                        if isinstance(accounts, list):
                            self._data[site] = [a for a in accounts if isinstance(a, dict)]
            except Exception:
                self._data = {}

    def save(self) -> None:
        payload = {"version": 1, "sites": self._data}
        _atomic_write(self.path, json.dumps(payload, ensure_ascii=False, indent=2).encode("utf-8"))

    def accounts(self, site: str) -> list[dict]:
        return self._data.setdefault(site, [])

    def get(self, site: str, acc_id: str) -> dict | None:
        for acc in self.accounts(site):
            if acc.get("id") == acc_id:
                return acc
        return None

    def ensure_single(self, site: str) -> dict:
        """单账号站点：返回唯一账号记录（不存在则创建占位）。"""
        accounts = self.accounts(site)
        if accounts:
            return accounts[0]
        acc = {"id": "default", "name": "", "logged_in": False, "added_at": now_text()}
        accounts.append(acc)
        self.save()
        return acc

    def upsert(self, site: str, acc: dict) -> dict:
        acc.setdefault("id", new_account_id())
        acc.setdefault("added_at", now_text())
        for idx, item in enumerate(self.accounts(site)):
            if item.get("id") == acc["id"]:
                merged = dict(item)
                merged.update(acc)
                self.accounts(site)[idx] = merged
                self.save()
                return merged
        self.accounts(site).append(acc)
        self.save()
        return acc

    def remove(self, site: str, acc_id: str) -> bool:
        accounts = self.accounts(site)
        for idx, item in enumerate(accounts):
            if item.get("id") == acc_id:
                del accounts[idx]
                self.save()
                return True
        return False

    def move(self, site: str, src: int, dst: int) -> bool:
        accounts = self.accounts(site)
        if 0 <= src < len(accounts) and 0 <= dst < len(accounts) and src != dst:
            item = accounts.pop(src)
            accounts.insert(dst, item)
            self.save()
            return True
        return False


# ---------------------------------------------------------------------------
# Cookie 快照（DPAPI 加密）
# ---------------------------------------------------------------------------

class CookieVault:
    def __init__(self, data_dir: Path):
        self.path = Path(data_dir) / "cookies.dat"

    def _read_all(self) -> dict:
        if not self.path.exists():
            return {}
        try:
            raw = dpapi_unprotect(self.path.read_bytes())
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def save(self, site: str, acc_id: str, cookies: list[dict]) -> None:
        data = self._read_all()
        data.setdefault(site, {})[acc_id] = cookies
        try:
            blob = dpapi_protect(json.dumps(data, ensure_ascii=False).encode("utf-8"))
            _atomic_write(self.path, blob)
        except Exception:
            pass

    def load(self, site: str, acc_id: str) -> list[dict]:
        data = self._read_all()
        return list(data.get(site, {}).get(acc_id, []))

    def drop(self, site: str, acc_id: str) -> None:
        data = self._read_all()
        site_data = data.get(site)
        if isinstance(site_data, dict) and acc_id in site_data:
            del site_data[acc_id]
            try:
                blob = dpapi_protect(json.dumps(data, ensure_ascii=False).encode("utf-8"))
                _atomic_write(self.path, blob)
            except Exception:
                pass
