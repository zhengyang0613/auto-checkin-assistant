"""JS 模板完整性单测：占位符、语法检查（node --check，可选）."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from checkin_assistant import js_templates  # noqa: E402

TEMPLATES = [
    "workbuddy_all.js", "workbuddy_legacy.js", "workbuddy_travel.js",
    "doubao.js", "traecn.js", "traecn_checkin.js", "pojie52.js", "nav2345.js", "soxo.js",
]


class TemplateTests(unittest.TestCase):
    def test_all_present(self) -> None:
        for name in TEMPLATES:
            text = js_templates.template(name)
            self.assertGreater(len(text), 500, name)

    def test_render_replaces_mode(self) -> None:
        for name in TEMPLATES:
            if name == "workbuddy_legacy.js":
                continue
            text = js_templates.render(name, "sign")
            self.assertNotIn("__MODE__", text, name)

    def test_legacy_placeholders(self) -> None:
        text = js_templates.render_legacy("tokenKey", '{"access_token":"a.b.c"}', True)
        self.assertNotIn("/*SEED*/", text)
        self.assertNotIn("/*SIGN_CALL*/", text)
        self.assertIn("daily-checkin", text)

    def test_node_syntax_check(self) -> None:
        node = shutil.which("node")
        if not node:
            self.skipTest("未找到 node，跳过语法检查")
        base = Path("D:/toolcache") if Path("D:/toolcache").exists() else None
        tmp = Path(tempfile.mkdtemp(prefix="checkin_js_", dir=str(base) if base else None))
        try:
            for name in TEMPLATES:
                if name == "workbuddy_legacy.js":
                    code = js_templates.render_legacy("k", '{"x":1}', True)
                else:
                    code = js_templates.render(name, "sign")
                target = tmp / (name + ".check.js")
                target.write_text("(" + code + ")", encoding="utf-8")
                proc = subprocess.run([node, "--check", str(target)], capture_output=True, text=True, timeout=30)
                self.assertEqual(proc.returncode, 0, f"{name}: {proc.stderr[-600:]}")
        finally:
            shutil.rmtree(tmp, ignore_errors=True)


if __name__ == "__main__":
    unittest.main(verbosity=2)
