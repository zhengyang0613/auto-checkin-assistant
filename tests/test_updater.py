"""版本比较、Release 解析、更新脚本生成与更新源请求测试."""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from unittest import mock

from checkin_assistant import updater


class VersionTest(unittest.TestCase):
    def test_parse(self):
        self.assertEqual(updater.parse_version("v1.3.2"), (1, 3, 2))
        self.assertEqual(updater.parse_version("V2.10.0-beta.1"), (2, 10, 0, 1))
        self.assertEqual(updater.parse_version("1.3"), (1, 3))
        self.assertEqual(updater.parse_version(""), ())
        self.assertEqual(updater.parse_version("abc"), ())

    def test_newer(self):
        self.assertTrue(updater.is_newer("1.3.2", "1.3.1"))
        self.assertTrue(updater.is_newer("v1.4", "1.3.9"))
        self.assertTrue(updater.is_newer("1.3.10", "1.3.9"))
        self.assertTrue(updater.is_newer("2.0.0", "1.99.99"))
        self.assertFalse(updater.is_newer("1.3.1", "1.3.1"))
        self.assertFalse(updater.is_newer("1.3.0", "1.3.1"))
        self.assertFalse(updater.is_newer("", "1.3.1"))
        self.assertFalse(updater.is_newer("bad", "1.3.1"))


class ReleaseParseTest(unittest.TestCase):
    SAMPLE = {
        "tag_name": "v1.3.3",
        "name": "自动签到助手 v1.3.3（Windows x64 安装包）",
        "body": "## 更新内容\n- 修复问题 A\n- 新增功能 B",
        "html_url": "https://github.com/zhengyang0613/auto-checkin-assistant/releases/tag/v1.3.3",
        "published_at": "2026-12-31T05:00:00Z",
        "assets": [
            {"name": "Source code (zip)", "size": 10, "browser_download_url": "https://x/s.zip"},
            {
                "name": "CheckinAssistant-V1.3.3-Windows-x64-Setup.exe",
                "size": 112800000,
                "browser_download_url": "https://x/setup.exe",
                "digest": "sha256:abc123",
            },
        ],
    }

    def test_parse_release(self):
        info = updater.parse_release(self.SAMPLE)
        self.assertEqual(info["version"], "1.3.3")
        self.assertEqual(info["tag"], "v1.3.3")
        self.assertEqual(info["asset_name"], "CheckinAssistant-V1.3.3-Windows-x64-Setup.exe")
        self.assertEqual(info["asset_url"], "https://x/setup.exe")
        self.assertEqual(info["asset_size"], 112800000)
        self.assertEqual(info["asset_digest"], "sha256:abc123")
        self.assertIn("新增功能 B", info["notes"])
        self.assertEqual(info["html_url"], self.SAMPLE["html_url"])

    def test_release_without_asset(self):
        payload = dict(self.SAMPLE, assets=[{"name": "only.zip", "size": 1, "browser_download_url": "https://x/a.zip"}])
        info = updater.parse_release(payload)
        self.assertEqual(info["asset_url"], "")
        self.assertEqual(info["asset_name"], "")


class RollbackTest(unittest.TestCase):
    @staticmethod
    def release(version: str, **changes):
        tag = f"v{version}"
        filename = f"CheckinAssistant-V{version}-Windows-x64-Setup.exe"
        record = {
            "tag_name": tag,
            "assets": [{
                "name": filename,
                "browser_download_url": f"https://github.com/{updater.REPO}/releases/download/{tag}/{filename}",
                "size": 6,
                "digest": "sha256:" + "1" * 64,
            }],
        }
        record.update(changes)
        return record

    def test_only_compatible_verified_releases_are_sorted(self):
        wrong_host = self.release("1.4.7")
        wrong_host["assets"][0]["browser_download_url"] = "https://example.com/setup.exe"
        wrong_digest = self.release("1.4.8")
        wrong_digest["assets"][0]["digest"] = "sha256:not-a-digest"
        items = [
            self.release("1.3.3"), self.release("1.4.0"), self.release("1.4.9"),
            self.release("1.4.4"), self.release("1.4.5", draft=True),
            self.release("1.4.6", prerelease=True), self.release("1.4.10"),
            self.release("1.4.11"), wrong_host, wrong_digest,
        ]
        versions = [info["version"] for info in updater.rollback_releases(items, "1.4.10")]
        self.assertEqual(versions, ["1.4.9", "1.4.4", "1.4.0"])

    def test_rollback_backs_up_data_without_moving_it(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / "data"
            data.mkdir()
            pointer = root / "CheckinAssistant.ini"
            pointer.write_bytes(b"[general]")
            test_files = {"accounts.json": b"account", "cookies.dat": b"protected", "tasks.json": b"task"}
            for name, content in test_files.items():
                (data / name).write_bytes(content)
            with mock.patch.object(updater.runtime, "data_dir", return_value=data), \
                    mock.patch.object(updater, "launch_pointer_file", return_value=pointer):
                backup = updater.backup_rollback_data("1.4.0")
            self.assertEqual(backup.parent, data / "rollback-backups")
            for name, content in test_files.items():
                self.assertEqual((data / name).read_bytes(), content)
                self.assertEqual((backup / name).read_bytes(), content)
            self.assertEqual((backup / pointer.name).read_bytes(), pointer.read_bytes())

    @unittest.skipUnless(os.name == "nt", "Windows-only installer")
    def test_verified_rollback_backs_up_before_starting_in_place_installer(self):
        fake_setup = b"setup!"
        release = updater.rollback_releases([self.release("1.4.0")], "1.4.1")[0]
        release["asset_digest"] = "sha256:" + hashlib.sha256(fake_setup).hexdigest()
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            data = root / "data"
            updates = data / "updates"
            updates.mkdir(parents=True)
            installer = updates / release["asset_name"]
            installer.write_bytes(fake_setup)
            (data / "tasks.json").write_bytes(b'{"tasks":[{"id":"task-1"}]}')
            (data / "accounts.json").write_bytes(b'{"workbuddy":[{"id":"account-1"}]}')

            def on_launch(*args, **kwargs):
                backups = list((data / "rollback-backups").glob("*/tasks.json"))
                self.assertEqual(len(backups), 1)
                self.assertEqual(backups[0].read_bytes(), (data / "tasks.json").read_bytes())
                self.assertEqual((backups[0].parent / "accounts.json").read_bytes(),
                                 (data / "accounts.json").read_bytes())
                self.assertIn(f'/DIR="{root}"', (updates / "apply_update.bat").read_text(encoding="utf-8"))

            with (
                mock.patch.object(updater.runtime, "data_dir", return_value=data),
                mock.patch.object(updater, "launch_pointer_file", return_value=root / "CheckinAssistant.ini"),
                mock.patch.object(updater, "current_install_dir", return_value=root),
                mock.patch.object(updater, "current_executable", return_value=str(root / "CheckinAssistant.exe")),
                mock.patch.object(updater.subprocess, "Popen", side_effect=on_launch) as launch,
            ):
                self.assertEqual(updater.apply_update_and_restart(installer, rollback=release), (True, ""))
            launch.assert_called_once()

    @unittest.skipUnless(os.name == "nt", "Windows-only installer")
    def test_rollback_refuses_changed_installer_without_opening_it(self):
        release = updater.rollback_releases([self.release("1.4.0")], "1.4.1")[0]
        with tempfile.TemporaryDirectory() as directory:
            installer = Path(directory) / release["asset_name"]
            installer.write_bytes(b"tamper")
            with mock.patch.object(updater, "current_install_dir", return_value=Path(directory)), \
                    mock.patch.object(updater, "current_executable", return_value=str(Path(directory) / "CheckinAssistant.exe")), \
                    mock.patch.object(updater.subprocess, "Popen") as launch:
                ok, message = updater.apply_update_and_restart(installer, rollback=release)
            self.assertFalse(ok)
            self.assertIn("校验失败", message)
            launch.assert_not_called()


class ApplyScriptTest(unittest.TestCase):
    def test_script_content(self):
        script = updater.build_apply_script(
            Path(r"D:\app\data\updates\CheckinAssistant-V1.3.3-Windows-x64-Setup.exe"),
            Path(r"D:\app"),
            r"D:\app\CheckinAssistant.exe",
            Path(r"D:\app\data\updates\apply_update.log"),
        )
        self.assertIn("/VERYSILENT", script)
        self.assertIn("/SUPPRESSMSGBOXES", script)
        self.assertIn("/NORESTART", script)
        self.assertIn('/DIR="D:\\app"', script)
        self.assertIn('/LOG="D:\\app\\data\\updates\\apply_update.log"', script)
        self.assertIn('start "" /wait "D:\\app\\data\\updates\\CheckinAssistant-V1.3.3-Windows-x64-Setup.exe"', script)
        self.assertIn('start "" "D:\\app\\CheckinAssistant.exe"', script)
        self.assertIn('del /f /q "D:\\app\\data\\updates\\CheckinAssistant-V1.3.3-Windows-x64-Setup.exe"', script)
        self.assertTrue(script.startswith("@echo off\r\n"))
        self.assertIn("ping -n 5 127.0.0.1 >nul", script)
        self.assertIn('if "%install_result%"=="0" del', script)
        self.assertIn("exit /b %install_result%", script)

    def test_source_mode_cannot_apply(self):
        ok, msg = updater.apply_update_and_restart(Path(r"D:\not\exists\setup.exe"))
        self.assertFalse(ok)
        self.assertTrue(msg)
        self.assertFalse(updater.is_frozen())

    def test_frozen_helpers(self):
        with mock.patch.object(updater.sys, "frozen", True, create=True), \
                mock.patch.object(updater.sys, "executable", r"D:\CheckinAssistant\CheckinAssistant.exe"):
            self.assertTrue(updater.is_frozen())
            self.assertEqual(updater.current_install_dir(), Path(r"D:\CheckinAssistant"))
            self.assertEqual(updater.current_executable(), r"D:\CheckinAssistant\CheckinAssistant.exe")


class _FeedHandler(BaseHTTPRequestHandler):
    payload: dict = {}
    status: int = 200

    def do_GET(self):  # noqa: N802
        body = json.dumps(self.payload).encode("utf-8")
        self.send_response(self.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):  # silence
        return


class FeedRequestTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), _FeedHandler)
        cls.port = cls.server.server_address[1]
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def _env(self):
        return {
            "CHECKIN_UPDATE_FEED": f"http://127.0.0.1:{self.port}/latest",
            "NO_PROXY": "127.0.0.1,localhost",
            "no_proxy": "127.0.0.1,localhost",
        }

    def test_fetch_ok(self):
        _FeedHandler.status = 200
        _FeedHandler.payload = ReleaseParseTest.SAMPLE
        with mock.patch.dict(os.environ, self._env()):
            info = updater.fetch_latest_release(timeout=5)
        self.assertEqual(info["version"], "1.3.3")
        self.assertEqual(info["asset_url"], "https://x/setup.exe")

    def test_fetch_error(self):
        _FeedHandler.status = 500
        _FeedHandler.payload = {"message": "boom"}
        with mock.patch.dict(os.environ, self._env()):
            with self.assertRaises(updater.UpdateError):
                updater.fetch_latest_release(timeout=5)


if __name__ == "__main__":
    unittest.main()
