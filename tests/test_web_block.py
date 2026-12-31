"""第三方资源拦截规则测试（web.is_blocked_host）."""

import unittest

from checkin_assistant.web import is_blocked_host


class BlockedHostTest(unittest.TestCase):
    def test_blocked(self):
        for host in (
            "translate.google.com",
            "translate.googleapis.com",
            "translate.google.cn",
            "gtranslate.net",
            "www.gtranslate.net",
            "static.cloudflareinsights.com",
            "css.v2ai.top",
            "CSS.V2AI.TOP",
        ):
            self.assertTrue(is_blocked_host(host), host)

    def test_allowed(self):
        for host in (
            "w1.soxo.top",
            "www.workbuddy.cn",
            "www.doubao.com",
            "www.trae.cn",
            "cdn.v2ai.top",
            "translate.example.com",
            "notgtranslate.net",
            "",
        ):
            self.assertFalse(is_blocked_host(host), host)


if __name__ == "__main__":
    unittest.main()
