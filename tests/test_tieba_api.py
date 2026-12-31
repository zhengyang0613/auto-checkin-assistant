"""百度贴吧签到核心单测（mock requests，不触网）."""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from checkin_assistant.plugins import tieba_api  # noqa: E402


class _FakeResp:
    def __init__(self, payload=None, text: str = ""):
        self._payload = payload
        self.text = text

    def json(self):
        if self._payload is None:
            raise ValueError("not json")
        return self._payload


class _FakeSession:
    def __init__(self, tbs="tbs-123", forums=None, sign_result=None):
        self.tbs = tbs
        self.forums = forums if forums is not None else []
        self.sign_result = sign_result or {"no": 0}
        self.signed = []
        self.cookies = mock.MagicMock()

    def get(self, url, timeout=15, **kw):
        if url.endswith("/dc/common/tbs"):
            return _FakeResp({"is_login": 1 if self.tbs else 0, "tbs": self.tbs})
        if url.endswith("/mo/q/newmoindex"):
            return _FakeResp({"no": 0, "data": {"like_forum": self.forums}})
        return _FakeResp({}, "")

    def post(self, url, data=None, headers=None, timeout=15, **kw):
        self.signed.append(data["kw"])
        result = self.sign_result(data["kw"]) if callable(self.sign_result) else self.sign_result
        return _FakeResp(result)


class TiebaVerifyTests(unittest.TestCase):
    def test_empty_bduss(self) -> None:
        res = tieba_api.tieba_verify("  ")
        self.assertFalse(res["ok"])
        self.assertEqual(res["message"], "BDUSS 不能为空")

    def test_invalid_bduss(self) -> None:
        with mock.patch.object(tieba_api, "_session", return_value=_FakeSession(tbs="")):
            res = tieba_api.tieba_verify("bad")
        self.assertFalse(res["ok"])
        self.assertIn("BDUSS 无效或已过期", res["message"])

    def test_valid_bduss(self) -> None:
        with mock.patch.object(tieba_api, "_session", return_value=_FakeSession()):
            res = tieba_api.tieba_verify("good")
        self.assertTrue(res["ok"])


class TiebaQueryTests(unittest.TestCase):
    def test_no_forums(self) -> None:
        with mock.patch.object(tieba_api, "_session", return_value=_FakeSession(forums=[])):
            res = tieba_api.tieba_query("good")
        self.assertEqual(res["message"], "没有关注任何贴吧")

    def test_some_signed(self) -> None:
        forums = [
            {"forum_name": "python", "is_sign": 1},
            {"forum_name": "c++", "is_sign": 0},
            {"forum_name": "windows", "is_sign": 0},
        ]
        with mock.patch.object(tieba_api, "_session", return_value=_FakeSession(forums=forums)):
            res = tieba_api.tieba_query("good")
        self.assertEqual(res["headline"], "今日已签到 1 / 3 个贴吧")
        self.assertEqual(res["signed"], 1)
        self.assertEqual(res["total"], 3)

    def test_all_signed(self) -> None:
        forums = [{"forum_name": "a", "is_sign": 1}, {"forum_name": "b", "is_sign": 1}]
        with mock.patch.object(tieba_api, "_session", return_value=_FakeSession(forums=forums)):
            res = tieba_api.tieba_query("good")
        self.assertIn("所有关注的贴吧今日已签到", res["message"])
        self.assertTrue(res["today_checked"])


class TiebaSignTests(unittest.TestCase):
    def test_sign_pending_only(self) -> None:
        forums = [
            {"forum_name": "a", "is_sign": 1},
            {"forum_name": "b", "is_sign": 0},
            {"forum_name": "c", "is_sign": 0},
        ]
        session = _FakeSession(forums=forums)

        def fake_result(kw):
            if kw == "b":
                return {"no": 0}
            return {"no": 1101, "error": "已经签到"}

        session.sign_result = fake_result
        with mock.patch.object(tieba_api, "_session", return_value=session), \
                mock.patch.object(tieba_api.time, "sleep", lambda *_: None):
            res = tieba_api.tieba_sign("good")
        self.assertEqual(session.signed, ["b", "c"])
        self.assertEqual(res["status"], "ok")
        self.assertIn("成功 2 个，失败 0 个", res["message"])
        self.assertIn("今日已签到共 3 个", res["message"])
        self.assertEqual(res["signed"], 3)

    def test_already_all_signed(self) -> None:
        forums = [{"forum_name": "a", "is_sign": 1}]
        session = _FakeSession(forums=forums)
        with mock.patch.object(tieba_api, "_session", return_value=session):
            res = tieba_api.tieba_sign("good")
        self.assertEqual(res["status"], "already")
        self.assertEqual(session.signed, [])

    def test_failure_message(self) -> None:
        forums = [{"forum_name": "a", "is_sign": 0}]
        session = _FakeSession(forums=forums, sign_result={"no": 1, "error": "系统繁忙"})
        with mock.patch.object(tieba_api, "_session", return_value=session), \
                mock.patch.object(tieba_api.time, "sleep", lambda *_: None):
            res = tieba_api.tieba_sign("good")
        self.assertEqual(res["status"], "fail")
        self.assertIn("失败 1 个", res["message"])
        self.assertIn("系统繁忙", res["detail"])


if __name__ == "__main__":
    unittest.main(verbosity=2)
