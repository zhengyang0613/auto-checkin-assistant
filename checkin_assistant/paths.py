"""运行目录、资源目录与默认数据目录."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from . import APP_NAME


def app_root() -> Path:
    """程序运行目录：源码模式为项目根目录，打包后为 exe 所在目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def resource_path(*parts: str) -> Path:
    return Path(__file__).resolve().parent / "resources" / Path(*parts)


def default_data_dir() -> Path:
    """默认数据目录（便携模式：程序目录下的 data/）。"""
    return app_root() / "data"


def app_data_dir() -> Path:
    """用户级兜底数据目录。"""
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / APP_NAME


def ensure_dir(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path
