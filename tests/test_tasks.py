"""计划任务模型、调度规则与存储测试."""

from __future__ import annotations

import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

from checkin_assistant.tasks import (
    TaskStore, describe_next_run, describe_schedule, is_due, next_run,
    normalize_schedule, parse_time, slot_key,
)


class ScheduleRuleTest(unittest.TestCase):
    def test_parse_time(self):
        self.assertEqual(parse_time("08:05"), (8, 5))
        self.assertEqual(parse_time("8:5"), (8, 0))  # 格式不合法回落默认
        self.assertEqual(parse_time("23:59"), (23, 59))
        self.assertEqual(parse_time(""), (8, 0))

    def test_normalize(self):
        self.assertEqual(normalize_schedule(None), {"mode": "daily", "time": "08:00"})
        self.assertEqual(normalize_schedule({"mode": "whatever"})["mode"], "daily")
        weekly = normalize_schedule({"mode": "weekly", "time": "9:30"})
        self.assertEqual(weekly["weekdays"], [0, 1, 2, 3, 4])
        self.assertEqual(weekly["time"], "09:30")
        monthly = normalize_schedule({"mode": "monthly", "days": [31, 1, 1, 0, 32, "x"]})
        self.assertEqual(monthly["days"], [1, 31])
        self.assertEqual(normalize_schedule({"mode": "monthly"})["days"], [1])

    def test_describe(self):
        self.assertEqual(describe_schedule({"mode": "daily", "time": "10:08"}), "每天的 10:08 执行")
        self.assertEqual(
            describe_schedule({"mode": "weekly", "time": "08:00", "weekdays": [0, 1, 2, 3, 4]}),
            "每周一、周二、周三、周四、周五 的 08:00 执行",
        )
        self.assertEqual(
            describe_schedule({"mode": "weekly", "time": "09:00", "weekdays": [0, 2, 4]}),
            "每周一、周三、周五 的 09:00 执行",
        )
        self.assertEqual(
            describe_schedule({"mode": "monthly", "time": "07:30", "days": [1, 15]}),
            "每月 1、15 日 的 07:30 执行",
        )
        self.assertEqual(describe_schedule({"mode": "daily", "time": "08:00"}), "每天的 08:00 执行")

    def test_is_due_daily(self):
        sched = {"mode": "daily", "time": "08:00"}
        self.assertTrue(is_due(sched, datetime(2026, 12, 31, 8, 0, 5)))
        self.assertFalse(is_due(sched, datetime(2026, 12, 31, 8, 1)))
        self.assertFalse(is_due(sched, datetime(2026, 12, 31, 7, 59)))

    def test_is_due_weekly(self):
        sched = {"mode": "weekly", "time": "09:00", "weekdays": [0, 2]}  # 周一、周三
        monday = datetime(2026, 12, 28, 9, 0)  # 2026-12-28 是周一
        wednesday = datetime(2026, 12, 30, 9, 0)
        tuesday = datetime(2026, 12, 29, 9, 0)
        self.assertTrue(is_due(sched, monday))
        self.assertTrue(is_due(sched, wednesday))
        self.assertFalse(is_due(sched, tuesday))

    def test_is_due_monthly(self):
        sched = {"mode": "monthly", "time": "06:30", "days": [1, 15]}
        self.assertTrue(is_due(sched, datetime(2026, 12, 15, 6, 30)))
        self.assertFalse(is_due(sched, datetime(2026, 12, 16, 6, 30)))
        self.assertFalse(is_due(sched, datetime(2026, 12, 15, 6, 31)))

    def test_slot_key(self):
        now = datetime(2026, 12, 31, 8, 0, 42)
        self.assertEqual(slot_key({"mode": "daily", "time": "08:00"}, now), "2026-12-31 08:00")

    def test_next_run(self):
        sched = {"mode": "daily", "time": "08:00"}
        self.assertEqual(next_run(sched, datetime(2026, 12, 31, 7, 0)), datetime(2026, 12, 31, 8, 0))
        self.assertEqual(next_run(sched, datetime(2026, 12, 31, 9, 0)), datetime(2027, 1, 1, 8, 0))
        monthly = {"mode": "monthly", "time": "10:00", "days": [1]}
        self.assertEqual(next_run(monthly, datetime(2026, 12, 31, 9, 0)), datetime(2027, 1, 1, 10, 0))
        weekly = {"mode": "weekly", "time": "09:00", "weekdays": [0]}
        # 2026-12-31 是周四，下个周一为 2027-01-04
        self.assertEqual(next_run(weekly, datetime(2026, 12, 31, 10, 0)), datetime(2027, 1, 4, 9, 0))
        self.assertTrue(describe_next_run(sched, datetime(2026, 12, 31, 7, 0)).startswith("今天 08:00"))
        self.assertTrue(describe_next_run(sched, datetime(2026, 12, 31, 9, 0)).startswith("明天 08:00"))


class _FakeSettings:
    def __init__(self, mapping):
        self.mapping = mapping

    def schedule(self, site: str):
        return self.mapping.get(site, (False, "08:00"))


class TaskStoreTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "tasks.json"
        self.store = TaskStore(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_update_delete_persist(self):
        task = self.store.add("WorkBuddy 每日签到", "workbuddy", {"mode": "daily", "time": "08:00"})
        self.assertTrue(task["id"].startswith("t-"))
        self.assertEqual(self.store.count(), (1, 1))
        reloaded = TaskStore(self.path)
        self.assertEqual(len(reloaded.all()), 1)
        self.assertEqual(reloaded.all()[0]["name"], "WorkBuddy 每日签到")

        updated = self.store.update(task["id"], name="改名", schedule={"mode": "weekly", "time": "09:30", "weekdays": [0, 4]})
        self.assertEqual(updated["name"], "改名")
        self.assertEqual(updated["schedule"]["weekdays"], [0, 4])
        self.assertEqual(self.store.count(), (1, 1))

        self.store.set_enabled(task["id"], False)
        self.assertEqual(self.store.count(), (1, 0))
        self.assertFalse(self.store.get(task["id"])["enabled"])

        self.assertTrue(self.store.delete(task["id"]))
        self.assertEqual(self.store.count(), (0, 0))
        self.assertFalse(self.store.delete(task["id"]))

    def test_add_defaults_name(self):
        task = self.store.add("", "all", {"mode": "daily", "time": "10:00"})
        self.assertEqual(task["site"], "all")
        self.assertEqual(task["name"], "全部已登录站点")

    def test_mark_slot_and_result(self):
        task = self.store.add("T", "v2free", {"mode": "daily", "time": "08:00"})
        self.store.mark_slot(task["id"], "2026-12-31 08:00", status="running")
        got = self.store.get(task["id"])
        self.assertEqual(got["last_slot"], "2026-12-31 08:00")
        self.assertEqual(got["last_status"], "running")
        self.assertTrue(got["last_run_at"])
        self.store.set_run_result(task["id"], "fail")
        self.assertEqual(self.store.get(task["id"])["last_status"], "fail")

    def test_corrupt_file_tolerated(self):
        self.path.write_text("{not-json", encoding="utf-8")
        store = TaskStore(self.path)
        self.assertEqual(store.all(), [])
        store.add("T", "all", {"mode": "daily", "time": "08:00"})
        data = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(data["version"], 1)
        self.assertEqual(len(data["tasks"]), 1)

    def test_migrate_from_settings(self):
        fake = _FakeSettings({"workbuddy": (True, "09:30"), "v2free": (True, "20:00"), "tieba": (False, "08:00")})
        created = self.store.migrate_from_settings(fake)
        self.assertEqual(created, 2)
        sites = sorted(t["site"] for t in self.store.all())
        self.assertEqual(sites, ["v2free", "workbuddy"])
        wb = next(t for t in self.store.all() if t["site"] == "workbuddy")
        self.assertEqual(wb["schedule"], {"mode": "daily", "time": "09:30"})
        # 已有任务时不重复迁移
        self.assertEqual(self.store.migrate_from_settings(fake), 0)


if __name__ == "__main__":
    unittest.main()
