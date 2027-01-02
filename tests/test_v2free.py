"""V2free 修复测试：soxo.js 行为（node 沙箱）、_apply 映射、登录页「记住我」自动勾选脚本."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from checkin_assistant import js_templates  # noqa: E402
from checkin_assistant.plugins.v2free import V2freePage  # noqa: E402
from checkin_assistant.web import _LOGIN_HINTS, _REMEMBER_JS  # noqa: E402

_SOXO_HARNESS = r"""
const fs = require('fs');
const [tplPath, mode, routesPath] = process.argv.slice(2);
const routes = JSON.parse(fs.readFileSync(routesPath, 'utf8'));
const calls = [];
global.setTimeout = function(fn){ setImmediate(fn); return 0; };
global.document = {
  createElement: function(){
    return {
      _h: '',
      set innerHTML(v){
        this._h = String(v);
        this.textContent = this._h
          .replace(/<script[\s\S]*?<\/script>|<style[\s\S]*?<\/style>/g, ' ')
          .replace(/<[^>]+>/g, ' ')
          .replace(/\s+/g, ' ')
          .trim();
      },
      get innerHTML(){ return this._h; },
      textContent: ''
    };
  }
};
global.fetch = async function(url, opts){
  const method = ((opts && opts.method) || 'GET').toUpperCase();
  const key = method + ' ' + url;
  calls.push(key);
  let list = routes[key] || [{status: 404, body: ''}];
  if (!Array.isArray(list)) list = [list];
  const item = list.length > 1 ? list.shift() : list[0];
  return {
    status: item.status,
    url: item.url || ('https://w1.soxo.top' + url),
    text: async function(){ return item.body || ''; }
  };
};
(async function(){
  const code = fs.readFileSync(tplPath, 'utf8');
  const fn = eval('(' + code + ')');
  const out = JSON.parse(await fn());
  console.log(JSON.stringify({ out: out, calls: calls }));
})().catch(function(e){ console.error(e && e.stack || e); process.exit(1); });
"""

_REMEMBER_HARNESS = r"""
const fs = require('fs');
const js = fs.readFileSync(process.argv[2], 'utf8');
function run(el){
  global.document = {
    getElementById: function(){ return el; },
    querySelector: function(){ return null; }
  };
  global.Event = function(type){ this.type = type; };
  return eval(js);
}
const el = { checked: false, events: [], dispatchEvent: function(e){ this.events.push(e.type); } };
const r1 = run(el);
const r2 = run(null);
console.log(JSON.stringify({ r1: r1, checked: el.checked, events: el.events, r2: r2 }));
"""

OLD = "2027-01-01 09:00:00"
USER_PAGE = (
    "<html><body><div>上次签到 :" + OLD + " check 今日未签到</div>"
    "<div>用户中心：[email&#160;protected]</div>"
    "<div>主套餐剩余:[VIP2] 85.55GB 今日已用: 1.74GB</div></body></html>"
)
USER_PAGE_AFTER = (
    "<html><body><div>上次签到 :2027-01-02 10:00:00 check 今日已签到</div>"
    "<div>主套餐剩余:[VIP2] 85.75GB</div></body></html>"
)
CHALLENGE = "<!DOCTYPE html><html><head><title>Just a moment...</title></head><body>Enable JavaScript and cookies to continue</body></html>"
CHECKIN_OK = json.dumps({"ret": 1, "msg": "获得了 100MB 流量.", "unflowtraffic": 100, "traffic": "85.65GB"})


class SoxoTemplateTest(unittest.TestCase):
    def setUp(self):
        self.node = shutil.which("node")
        if not self.node:
            self.skipTest("未找到 node，跳过 soxo.js 行为测试")
        self.tmp = tempfile.TemporaryDirectory()

    def tearDown(self):
        if getattr(self, "tmp", None) is not None:
            self.tmp.cleanup()

    def _run(self, mode: str, routes: dict) -> dict:
        base = Path(self.tmp.name)
        tpl = base / "soxo.js"
        tpl.write_text(js_templates.render("soxo.js", mode), encoding="utf-8")
        harness = base / "harness.js"
        harness.write_text(_SOXO_HARNESS, encoding="utf-8")
        routes_file = base / "routes.json"
        routes_file.write_text(json.dumps(routes, ensure_ascii=False), encoding="utf-8")
        proc = subprocess.run(
            [self.node, str(harness), str(tpl), mode, str(routes_file)],
            capture_output=True, text=True, timeout=40, encoding="utf-8", errors="replace",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr[-1200:])
        return json.loads(proc.stdout.strip().splitlines()[-1])

    def test_sign_success_and_traffic_parse(self):
        result = self._run("sign", {
            "GET /user": [{"status": 200, "body": USER_PAGE}, {"status": 200, "body": USER_PAGE_AFTER}],
            "POST /user/checkin": [{"status": 200, "body": CHECKIN_OK}],
        })
        out, calls = result["out"], result["calls"]
        self.assertTrue(out["action"] == "ok", out)
        self.assertIn("100MB", out["reward"])
        self.assertEqual(out["traffic"], "85.75GB")  # 签到后二次读取最新流量
        self.assertTrue(out["checkedToday"])
        self.assertFalse(out["challenge"])
        self.assertFalse(out["authExpired"])
        self.assertEqual(calls.count("POST /user/checkin"), 1)

    def test_traffic_legacy_wording(self):
        page = "<html><body><div>上次签到 :" + OLD + " 剩余流量 89.7 GB</div></body></html>"
        result = self._run("query", {"GET /user": [{"status": 200, "body": page}]})
        self.assertEqual(result["out"]["traffic"], "89.7GB")
        self.assertFalse(result["out"]["checkedToday"])

    def test_challenge_page_returns_flag(self):
        result = self._run("query", {"GET /user": [{"status": 503, "body": CHALLENGE}]})
        self.assertTrue(result["out"]["challenge"])
        self.assertIn("503", result["out"]["error"])

    def test_challenge_on_checkin_post(self):
        page = "<html><body><div>上次签到 :" + OLD + " 今日未签到 主套餐剩余:85.55GB</div></body></html>"
        result = self._run("sign", {
            "GET /user": [{"status": 200, "body": page}],
            "POST /user/checkin": [{"status": 503, "body": CHALLENGE}],
        })
        self.assertTrue(result["out"]["challenge"])
        self.assertEqual(result["calls"].count("POST /user/checkin"), 1)
        self.assertEqual(result["out"]["action"], "none")

    def test_plain_503_retried_in_page(self):
        page = "<html><body><div>上次签到 :" + OLD + " 今日未签到</div></body></html>"
        result = self._run("sign", {
            "GET /user": [{"status": 200, "body": page}, {"status": 200, "body": USER_PAGE_AFTER}],
            "POST /user/checkin": [
                {"status": 503, "body": "Service Temporarily Unavailable"},
                {"status": 200, "body": CHECKIN_OK},
            ],
        })
        out, calls = result["out"], result["calls"]
        self.assertTrue(out["action"] == "ok", out)
        self.assertEqual(calls.count("POST /user/checkin"), 2)
        self.assertFalse(out["challenge"])

    def test_rate_limited_retried_in_page(self):
        page = "<html><body><div>上次签到 :" + OLD + " 今日未签到</div></body></html>"
        result = self._run("sign", {
            "GET /user": [{"status": 200, "body": page}, {"status": 200, "body": USER_PAGE_AFTER}],
            "POST /user/checkin": [
                {"status": 200, "body": json.dumps({"ret": 0, "msg": "请求过于频繁，请稍后再试"}, ensure_ascii=False)},
                {"status": 200, "body": CHECKIN_OK},
            ],
        })
        out, calls = result["out"], result["calls"]
        self.assertTrue(out["action"] == "ok", out)
        self.assertEqual(calls.count("POST /user/checkin"), 2)

    def test_already_checked_skips_post(self):
        today_page = "<html><body>上次签到 :2027-01-02 08:30:00 check 今日已签到</body></html>"
        import datetime
        today = datetime.date.today().strftime("%Y-%m-%d")
        page = today_page.replace("2027-01-02", today)
        result = self._run("sign", {"GET /user": [{"status": 200, "body": page}]})
        out = result["out"]
        self.assertEqual(out["action"], "already")
        self.assertTrue(out["checkedToday"])
        self.assertEqual(result["calls"].count("POST /user/checkin"), 0)

    def test_auth_expired_detected(self):
        login_page = "<html><body><form>确认登录 忘记密码</form></body></html>"
        result = self._run("query", {"GET /user": [{"status": 200, "body": login_page, "url": "https://w1.soxo.top/auth/login"}]})
        self.assertTrue(result["out"]["authExpired"])


class ApplyMappingTest(unittest.TestCase):
    def test_challenge_json_maps_to_fail(self):
        res = V2freePage._apply(None, "sign", True, json.dumps({"challenge": True, "error": "签到请求返回 503 人机验证"}))
        self.assertEqual(res["status"], "fail")
        self.assertIn("503", res["message"])
        self.assertIn("人机验证", res["message"])

    def test_expired_and_error_mapping(self):
        res = V2freePage._apply(None, "query", True, json.dumps({"authExpired": True}))
        self.assertEqual(res["status"], "expired")
        self.assertTrue(res.get("login_expired"))
        res2 = V2freePage._apply(None, "query", True, json.dumps({"error": "网络连接失败"}))
        self.assertEqual(res2["status"], "fail")
        self.assertIn("网络连接失败", res2["message"])
        res3 = V2freePage._apply(None, "sign", False, "页面加载超时，请检查网络后重试")
        self.assertEqual(res3["status"], "fail")


class RememberMeScriptTest(unittest.TestCase):
    def test_hint_mentions_remember(self):
        self.assertIn("记住我", _LOGIN_HINTS["v2free"])

    def test_remember_js_checks_hidden_checkbox(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("未找到 node，跳过记住我脚本测试")
        with tempfile.TemporaryDirectory() as tmp:
            js_file = Path(tmp) / "remember.js"
            js_file.write_text(_REMEMBER_JS, encoding="utf-8")
            harness = Path(tmp) / "h.js"
            harness.write_text(_REMEMBER_HARNESS, encoding="utf-8")
            proc = subprocess.run(
                [node, str(harness), str(js_file)],
                capture_output=True, text=True, timeout=30, encoding="utf-8", errors="replace",
            )
            self.assertEqual(proc.returncode, 0, proc.stderr[-800:])
            data = json.loads(proc.stdout.strip())
            self.assertEqual(data["r1"], "checked")
            self.assertTrue(data["checked"])
            self.assertIn("change", data["events"])
            self.assertEqual(data["r2"], "none")


if __name__ == "__main__":
    unittest.main()
