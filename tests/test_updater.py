"""版本比较、Release 解析、更新脚本生成与更新源请求测试."""

from __future__ import annotations

import json
import os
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
