"""运行期全局上下文：设置、账号库、Cookie 保险箱。"""

from __future__ import annotations

from pathlib import Path

from .store import AccountStore, CookieVault, Settings

_settings: Settings | None = None
_accounts: AccountStore | None = None
_vault: CookieVault | None = None


def init(settings: Settings) -> None:
    global _settings, _accounts, _vault
    _settings = settings
    _accounts = AccountStore(settings.data_dir)
    _vault = CookieVault(settings.data_dir)


def settings() -> Settings:
    assert _settings is not None, "runtime.init() 尚未调用"
    return _settings


def accounts() -> AccountStore:
    assert _accounts is not None, "runtime.init() 尚未调用"
    return _accounts


def vault() -> CookieVault:
    assert _vault is not None, "runtime.init() 尚未调用"
    return _vault


def data_dir() -> Path:
    return settings().data_dir


def reload_accounts() -> None:
    global _accounts, _vault
    if _settings is None:
        return
    _accounts = AccountStore(_settings.data_dir)
    _vault = CookieVault(_settings.data_dir)
