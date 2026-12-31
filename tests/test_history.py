"""运行日志存储与格式化测试."""

from __future__ import annotations

import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from checkin_assistant.history import (
    MAX_RECORDS, RunStore, format_display_time, format_duration, trigger_label, trigger_text,
)


class FormatTest(unittest.TestCase):
    def test_display_time(self):
        now = datetime.now()
        today = now.strftime("%Y-%m-%d") + " 09:05:00"
        self.assertEqual(format_display_time(today), "今天 09:05")
        yesterday = (now - timedelta(days=1)).strftime("%Y-%m-%d") + " 18:30:00"
        self.assertEqual(format_display_time(yesterday), "昨天 18:30")
        self.assertEqual(format_display_time(""), "—")
        self.assertEqual(format_display_time("bad"), "bad")
        self.assertRegex(format_display_time("2020-02-03 04:05:06"), r"^2020-02-03 04:05$")

    def test_duration(self):
        self.assertEqual(format_duration(0), "—")
        self.assertEqual(format_duration(850), "850 毫秒")
        self.assertEqual(format_duration(1500), "1.5 秒")
        self.assertEqual(format_duration(65000), "1 分 5 秒")

    def test_trigger_text(self):
        self.assertEqual(trigger_label("schedule"), "计划")
        self.assertEqual(trigger_text({"trigger": "manual", "name": "一键签到"}), "[手动] 一键签到")
        self.assertEqual(trigger_text({"trigger": "schedule", "name": "每日任务"}), "[计划] 每日任务")


class RunStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "run_history.json"
        self.store = RunStore(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_update_persist(self):
        rec = self.store.add({"name": "WorkBuddy 每日签到", "site": "workbuddy", "trigger": "schedule"})
        self.assertTrue(rec["id"].startswith("r-"))
        self.assertEqual(rec["status"], "running")
        self.assertIsNone(rec["ok"])
        self.assertEqual(self.store.stats(), {"total": 1, "ok": 0, "fail": 0, "running": 1})

        updated = self.store.update(rec["id"], status="ok", ok=True, summary="成功 2，失败 0", duration_ms=1200)
        self.assertEqual(updated["status"], "ok")
        self.assertEqual(self.store.stats(), {"total": 1, "ok": 1, "fail": 0, "running": 0})

        reloaded = RunStore(self.path)
        self.assertEqual(len(reloaded.list()), 1)
        self.assertEqual(reloaded.list()[0]["summary"], "成功 2，失败 0")
        self.assertEqual(reloaded.get(rec["id"])["status"], "ok")

    def test_newest_first_and_trim(self):
        for i in range(MAX_RECORDS + 5):
            self.store.add({"name": f"task-{i}"})
        records = self.store.list()
        self.assertEqual(len(records), MAX_RECORDS)
        self.assertEqual(records[0]["name"], f"task-{MAX_RECORDS + 4}")
        self.assertEqual(records[-1]["name"], "task-5")

    def test_clear_and_missing(self):
        self.store.add({"name": "a"})
        self.assertEqual(self.store.clear(), 1)
        self.assertEqual(self.store.list(), [])
        self.assertEqual(self.store.stats()["total"], 0)

    def test_corrupt_file(self):
        self.path.write_text("not json", encoding="utf-8")
        store = RunStore(self.path)
        self.assertEqual(store.list(), [])
        store.add({"name": "x"})
        self.assertTrue(self.path.is_file())


if __name__ == "__main__":
    unittest.main()
