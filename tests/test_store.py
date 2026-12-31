"""存储层单测：DPAPI、Settings、AccountStore、CookieVault."""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from checkin_assistant.store import (  # noqa: E402
    AccountStore, CookieVault, Settings, dpapi_protect, dpapi_unprotect,
)


class _TempDirCase(unittest.TestCase):
    def setUp(self) -> None:
        base = Path("D:/toolcache") if Path("D:/toolcache").exists() else None
        self.tmp = Path(tempfile.mkdtemp(prefix="checkin_test_", dir=str(base) if base else None))

    def tearDown(self) -> None:
        shutil.rmtree(self.tmp, ignore_errors=True)


class DpapiTests(unittest.TestCase):
    def test_roundtrip_unicode(self) -> None:
        raw = '{"name":"测试账号","cookie":"BDUSS=abc"'.encode("utf-8")
        blob = dpapi_protect(raw)
        self.assertTrue(blob.startswith(b"DPAPI:"))
        self.assertEqual(dpapi_unprotect(blob), raw)

    def test_fallback_prefixes(self) -> None:
        self.assertEqual(dpapi_unprotect(b"PLAIN:hello"), b"hello")
        self.assertEqual(dpapi_unprotect(b"B64:aGVsbG8="), b"hello")


class SettingsTests(_TempDirCase):
    def test_defaults_and_persist(self) -> None:
        s = Settings(self.tmp, write_pointer=False)
        self.assertEqual(s.timeout_sec(), 20)
        self.assertFalse(s.get_bool("auto_start"))
        self.assertTrue(s.get_bool("close_to_tray"))
        s.set("auto_sign_on_start", True)
        s.set("timeout_sec_dummy", 1)
        s.set_schedule("workbuddy", True, "08:30")

        s2 = Settings(self.tmp, write_pointer=False)
        self.assertTrue(s2.get_bool("auto_sign_on_start"))
        self.assertEqual(s2.schedule("workbuddy"), (True, "08:30"))
        self.assertEqual(s2.schedule("doubao"), (False, "08:00"))

    def test_timeout_clamped(self) -> None:
        s = Settings(self.tmp, write_pointer=False)
        s.set("request_timeout", 999, save=False)
        self.assertEqual(s.timeout_sec(), 60)
        s.set("request_timeout", 1, save=False)
        self.assertEqual(s.timeout_sec(), 5)

    def test_migrate_data_dir(self) -> None:
        s = Settings(self.tmp, write_pointer=False)
        s.set("start_page", "doubao")
        target = self.tmp / "moved"
        ok, msg = s.migrate_data_dir(target)
        self.assertTrue(ok, msg)
        self.assertTrue((target / "config.ini").exists())
        ok2, msg2 = s.migrate_data_dir(target)
        self.assertTrue(ok2)
        # 非空目标目录拒绝迁移
        other = self.tmp / "other"
        other.mkdir()
        (other / "x.txt").write_text("x", encoding="utf-8")
        ok3, msg3 = s.migrate_data_dir(other)
        self.assertFalse(ok3)
        self.assertIn("同名文件", msg3)


class AccountStoreTests(_TempDirCase):
    def test_crud_and_move(self) -> None:
        store = AccountStore(self.tmp)
        a = store.upsert("workbuddy", {"id": "a1", "name": "甲", "logged_in": True})
        store.upsert("workbuddy", {"id": "a2", "name": "乙", "logged_in": True})
        store.upsert("workbuddy", {"id": "a3", "name": "丙", "logged_in": True})
        self.assertEqual([x["id"] for x in store.accounts("workbuddy")], ["a1", "a2", "a3"])
        self.assertTrue(store.move("workbuddy", 0, 2))
        self.assertEqual([x["id"] for x in store.accounts("workbuddy")], ["a2", "a3", "a1"])
        self.assertEqual(store.get("workbuddy", "a2")["name"], "乙")
        self.assertTrue(store.remove("workbuddy", "a3"))
        self.assertEqual(len(AccountStore(self.tmp).accounts("workbuddy")), 2)
        self.assertEqual(a["id"], "a1")

    def test_single_account(self) -> None:
        store = AccountStore(self.tmp)
        acc = store.ensure_single("tieba")
        self.assertEqual(acc["id"], "default")
        acc["logged_in"] = True
        acc["bduss"] = "xxx"
        store.save()
        again = AccountStore(self.tmp).ensure_single("tieba")
        self.assertTrue(again["logged_in"])
        self.assertEqual(again["bduss"], "xxx")


class CookieVaultTests(_TempDirCase):
    def test_encrypted_roundtrip(self) -> None:
        vault = CookieVault(self.tmp)
        cookies = [{"name": "BDUSS", "value": "secret", "domain": ".baidu.com", "path": "/"}]
        vault.save("tieba", "default", cookies)
        raw = (self.tmp / "cookies.dat").read_bytes()
        self.assertNotIn(b"secret", raw)  # DPAPI 加密后不应出现明文
        self.assertEqual(CookieVault(self.tmp).load("tieba", "default"), cookies)
        vault.drop("tieba", "default")
        self.assertEqual(CookieVault(self.tmp).load("tieba", "default"), [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
