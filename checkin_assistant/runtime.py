"""运行期全局上下文：设置、账号库、Cookie 保险箱、定时任务与运行日志。"""

from __future__ import annotations

from pathlib import Path

from .history import RunStore
from .store import AccountStore, CookieVault, Settings
from .tasks import TaskStore

_settings: Settings | None = None
_accounts: AccountStore | None = None
_vault: CookieVault | None = None
_tasks: TaskStore | None = None
_runs: RunStore | None = None


def init(settings: Settings) -> None:
    global _settings, _accounts, _vault, _tasks, _runs
    _settings = settings
    _accounts = AccountStore(settings.data_dir)
    _vault = CookieVault(settings.data_dir)
    _tasks = TaskStore(settings.data_dir / "tasks.json")
    _runs = RunStore(settings.data_dir / "run_history.json")
    # 首次升级：把旧版「设置 → 每日定时」里启用的站点导入为计划任务
    try:
        _tasks.migrate_from_settings(settings)
    except Exception:
        pass
    # v1.4.0：版本检测移到首页后，旧默认起始页（workbuddy）统一迁到首页
    try:
        if settings.get("start_page", "home") == "workbuddy":
            settings.set("start_page", "home", save=False)
            settings.save()
    except Exception:
        pass


def settings() -> Settings:
    assert _settings is not None, "runtime.init() 尚未调用"
    return _settings


def accounts() -> AccountStore:
    assert _accounts is not None, "runtime.init() 尚未调用"
    return _accounts


def vault() -> CookieVault:
    assert _vault is not None, "runtime.init() 尚未调用"
    return _vault


def tasks() -> TaskStore:
    assert _tasks is not None, "runtime.init() 尚未调用"
    return _tasks


def runs() -> RunStore:
    assert _runs is not None, "runtime.init() 尚未调用"
    return _runs


def data_dir() -> Path:
    return settings().data_dir


def reload_accounts() -> None:
    global _accounts, _vault
    if _settings is None:
        return
    _accounts = AccountStore(_settings.data_dir)
    _vault = CookieVault(_settings.data_dir)
