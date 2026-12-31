"""调度器执行流程测试（假页面，不启动浏览器）."""

from __future__ import annotations

import os
import tempfile
import unittest
from datetime import datetime
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QEventLoop, QObject, QTimer
from PySide6.QtWidgets import QApplication

app = QApplication.instance() or QApplication([])

from checkin_assistant import runtime
from checkin_assistant.scheduler import Scheduler, failed_count
from checkin_assistant.store import Settings
from checkin_assistant.tasks import slot_key


class FakePage(QObject):
    def __init__(self, site: str, title: str, summary: str = "成功 1，失败 0"):
        super().__init__()
        self.site_id = site
        self.page_title = title
        self.summary = summary
        self.calls: list[str] = []
        self._busy = False

    def is_busy(self) -> bool:
        return self._busy

    def default_command(self) -> str:
        return "sign"

    def auto_command(self) -> str:
        return "all"

    def run_command(self, key: str, on_finished=None) -> None:
        self.calls.append(key)
        if self._busy:
            return
        self._busy = True

        def done() -> None:
            self._busy = False
            if on_finished is not None:
                on_finished(self.summary)

        QTimer.singleShot(10, done)


class SchedulerTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.settings = Settings(Path(self.tmp.name), write_pointer=False)
        runtime.init(self.settings)
        runtime.accounts().upsert("workbuddy", {"id": "a1", "name": "甲", "logged_in": True})
        runtime.accounts().upsert("v2free", {"id": "default", "name": "乙", "logged_in": True})
        self.pages = [
            FakePage("workbuddy", "WorkBuddy 多账号签到"),
            FakePage("v2free", "V2free 每日签到"),
        ]
        self.sched = Scheduler(self.settings, lambda: self.pages)

    def tearDown(self):
        self.sched.stop()
        self.tmp.cleanup()

    def _wait_finished(self, timeout_ms: int = 3000) -> dict:
        loop = QEventLoop()
        result: dict = {}

        def on_finished(rec: dict) -> None:
            result.update(rec)
            loop.quit()

        self.sched.run_finished.connect(on_finished)
        QTimer.singleShot(timeout_ms, loop.quit)
        loop.exec()
        try:
            self.sched.run_finished.disconnect(on_finished)
        except Exception:
            pass
        return result

    def test_failed_count(self):
        self.assertEqual(failed_count("成功 2，失败 1"), 1)
        self.assertEqual(failed_count("全部失败 3"), 3)
        self.assertEqual(failed_count("成功 2，失败 0"), 0)
        self.assertEqual(failed_count(""), 0)

    def test_single_site_success(self):
        task = runtime.tasks().add("WB 每日签到", "workbuddy", {"mode": "daily", "time": "08:00"})
        started, msg = self.sched.run_task(task, trigger="manual")
        self.assertTrue(started, msg)
        rec = self._wait_finished()
        self.assertEqual(rec.get("status"), "ok")
        self.assertTrue(rec.get("ok"))
        self.assertEqual(rec.get("name"), "WB 每日签到")
        self.assertEqual(rec.get("trigger"), "manual")
        self.assertEqual(len(rec.get("details") or []), 1)
        self.assertEqual(rec["details"][0]["site"], "workbuddy")
        self.assertTrue(rec["details"][0]["ok"])
        # 单站点任务用 auto_command（all）
        self.assertEqual(self.pages[0].calls, ["all"])
        # 运行记录已落盘，任务最近状态更新
        self.assertEqual(runtime.runs().stats()["ok"], 1)
        self.assertEqual(runtime.tasks().get(task["id"])["last_status"], "ok")

    def test_all_sites_partial_failure(self):
        self.pages[1].summary = "登录已失效，失败 1"
        task = runtime.tasks().add("全部站点签到", "all", {"mode": "daily", "time": "09:00"})
        started, msg = self.sched.run_task(task, trigger="schedule")
        self.assertTrue(started, msg)
        rec = self._wait_finished()
        self.assertEqual(rec.get("status"), "fail")
        self.assertFalse(rec.get("ok"))
        self.assertEqual(len(rec["details"]), 2)
        self.assertEqual(rec["summary"], "1 个站点成功，1 个失败")
        self.assertEqual(runtime.tasks().get(task["id"])["last_status"], "fail")
        # 失败不会卡住调度器
        self.assertFalse(self.sched.is_busy())

    def test_quick_all_uses_default_command(self):
        started, msg = self.sched.run_quick_all(trigger="manual")
        self.assertTrue(started, msg)
        rec = self._wait_finished()
        self.assertEqual(rec.get("name"), "一键签到已登录账号")
        self.assertEqual(rec.get("site"), "all")
        self.assertTrue(rec.get("ok"))
        self.assertEqual([p.calls for p in self.pages], [["sign"], ["sign"]])

    def test_startup_quick_all(self):
        started, _msg = self.sched.run_quick_all(trigger="startup", name="开机自动签到", command_mode="auto")
        self.assertTrue(started)
        rec = self._wait_finished()
        self.assertEqual(rec.get("trigger"), "startup")
        self.assertEqual(rec.get("name"), "开机自动签到")
        self.assertEqual([p.calls for p in self.pages], [["all"], ["all"]])

    def test_instant_fails_recorded(self):
        # 未知站点
        task = {"id": "", "name": "未知站点任务", "site": "nonexistent"}
        started, msg = self.sched.run_task(task, trigger="manual")
        self.assertFalse(started)
        self.assertIn("未知站点", msg)
        stats = runtime.runs().stats()
        self.assertEqual(stats["total"], 1)
        self.assertEqual(stats["fail"], 1)
        latest = runtime.runs().list()[0]
        self.assertEqual(latest["status"], "fail")
        self.assertIn("未知站点", latest["error"])

        # 没有已登录账号的站点
        self.pages.append(FakePage("tieba", "百度贴吧签到"))
        task2 = {"id": "", "name": "贴吧签到", "site": "tieba"}
        started2, msg2 = self.sched.run_task(task2, trigger="manual")
        self.assertFalse(started2)
        self.assertIn("没有已登录账号", msg2)
        self.assertEqual(runtime.runs().stats()["total"], 2)

        # 没有任何已登录账号时的一键签到
        started3, msg3 = self.sched.run_quick_all(trigger="manual")
        self.assertTrue(started3)  # workbuddy/v2free 仍有账号
        self._wait_finished()

    def test_busy_reject(self):
        task = runtime.tasks().add("WB", "workbuddy", {"mode": "daily", "time": "08:00"})
        started, _ = self.sched.run_task(task, trigger="manual")
        self.assertTrue(started)
        self.assertTrue(self.sched.is_busy())
        started2, msg2 = self.sched.run_task(task, trigger="manual")
        self.assertFalse(started2)
        self.assertIn("已有任务正在执行", msg2)
        self._wait_finished()
        self.assertFalse(self.sched.is_busy())

    def test_due_tick_runs_once_per_slot(self):
        now = datetime.now()
        task = runtime.tasks().add("WB 自动", "workbuddy", {"mode": "daily", "time": now.strftime("%H:%M")})
        self.sched._run_due_tasks()
        rec = self._wait_finished()
        self.assertEqual(rec.get("trigger"), "schedule")
        self.assertEqual(rec.get("task_id"), task["id"])
        stored = runtime.tasks().get(task["id"])
        self.assertEqual(stored["last_slot"], slot_key(stored["schedule"], now))
        self.assertEqual(stored["last_status"], "ok")
        total = runtime.runs().stats()["total"]
        # 同一分钟内再次巡检不会重复执行
        self.sched._run_due_tasks()
        self.assertEqual(runtime.runs().stats()["total"], total)
        self.assertEqual(self.pages[0].calls, ["all"])

    def test_disabled_task_not_triggered(self):
        now = datetime.now()
        runtime.tasks().add("停用任务", "workbuddy", {"mode": "daily", "time": now.strftime("%H:%M")}, enabled=False)
        self.sched._run_due_tasks()
        self.assertEqual(runtime.runs().stats()["total"], 0)
        self.assertEqual(self.pages[0].calls, [])

    def test_wrong_weekday_not_triggered(self):
        now = datetime.now()
        other_day = (now.weekday() + 1) % 7
        runtime.tasks().add("明天才跑", "workbuddy", {"mode": "weekly", "time": now.strftime("%H:%M"), "weekdays": [other_day]})
        self.sched._run_due_tasks()
        self.assertEqual(runtime.runs().stats()["total"], 0)


if __name__ == "__main__":
    unittest.main()
