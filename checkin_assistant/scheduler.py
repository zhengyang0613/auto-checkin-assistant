"""计划任务调度 + 失败重试巡检 + 运行日志记录.

- 每 20 秒检查一次 tasks.json 中的计划任务，到点（每天 / 每周 / 每月）触发执行
- 每次执行（计划触发 / 手动运行 / 开机自动签到）都会创建一条运行记录写入 run_history.json
- 同一时刻只允许一个任务在跑（页面之间共享浏览器内核，串行执行）
- 继续保留各站点页面的失败自动重试巡检（retry_due）
"""

from __future__ import annotations

import re
import time
from datetime import datetime
from typing import Callable, Iterable

from PySide6.QtCore import QObject, QTimer, Signal

from . import runtime
from .history import now_text
from .tasks import is_due, short_site_label, slot_key

RUN_TIMEOUT_MS = 15 * 60 * 1000  # 单次运行最长 15 分钟，超时按失败记录


def failed_count(summary: str) -> int:
    """从页面返回的摘要里解析失败数量（如「成功 2，失败 1」）."""
    match = re.search(r"失败\s*(\d+)", str(summary or ""))
    return int(match.group(1)) if match else 0


class Scheduler(QObject):
    """计划任务调度器."""

    run_recorded = Signal(dict)  # 运行记录创建 / 更新（运行日志页刷新用）
    run_finished = Signal(dict)  # 一次运行结束（含最终结果）

    def __init__(self, settings, pages_provider: Callable[[], Iterable], parent: QObject | None = None):
        super().__init__(parent)
        self._settings = settings
        self._pages_provider = pages_provider
        self._tick_timer = QTimer(self)
        self._tick_timer.setInterval(20_000)
        self._tick_timer.timeout.connect(self._tick)
        self._busy = False
        self._run_id = ""
        self._run_targets_count = 0
        self._run_started_mono = 0.0
        self._timeout_timer = QTimer(self)
        self._timeout_timer.setSingleShot(True)
        self._timeout_timer.setInterval(RUN_TIMEOUT_MS)
        self._timeout_timer.timeout.connect(self._on_timeout)

    # ------------------------------------------------------------------ 生命周期
    def start(self) -> None:
        self._tick_timer.start()

    def stop(self) -> None:
        self._tick_timer.stop()
        self._timeout_timer.stop()

    def is_busy(self) -> bool:
        return self._busy

    # ------------------------------------------------------------------ 页面工具
    def _site_pages(self) -> list:
        out = []
        for page in list(self._pages_provider()):
            if getattr(page, "site_id", ""):
                out.append(page)
        return out

    def _page_for(self, site: str):
        for page in self._site_pages():
            if page.site_id == site:
                return page
        return None

    @staticmethod
    def _has_logged_in(site: str) -> bool:
        accounts = runtime.accounts().accounts(site)
        return any(a.get("logged_in") and not a.get("auth_expired") for a in accounts)

    # ------------------------------------------------------------------ 定时巡检
    def _tick(self) -> None:
        self._run_due_tasks()
        for page in list(self._pages_provider()):
            try:
                page.retry_due()
            except Exception:
                pass

    def _run_due_tasks(self) -> None:
        now = datetime.now()
        store = runtime.tasks()
        for task in store.all():
            if not task.get("enabled"):
                continue
            schedule = task.get("schedule") or {}
            if not is_due(schedule, now):
                continue
            key = slot_key(schedule, now)
            if task.get("last_slot") == key:
                continue
            if self._busy:
                # 当前有任务在跑：不占用槽位，同一分钟内后续巡检会再尝试
                continue
            store.mark_slot(task["id"], key, status="running")
            started, _msg = self.run_task(task, trigger="schedule")
            if not started:
                store.set_run_result(task["id"], "fail")

    # ------------------------------------------------------------------ 对外接口
    def run_task(self, task: dict, trigger: str = "manual") -> tuple[bool, str]:
        """执行一个计划任务；返回 (是否已启动, 提示信息)."""
        if self._busy:
            return False, "已有任务正在执行，请稍后重试"
        site = str(task.get("site") or "all")
        command_mode = str(task.get("command_mode") or "auto")
        if site == "all":
            targets = [p for p in self._site_pages() if self._has_logged_in(p.site_id) and not p.is_busy()]
            if not targets:
                msg = "当前没有可执行的已登录账号（或相关站点正在处理其他任务）"
                self._record_instant_fail(task, trigger, msg)
                return False, msg
            self._start_run(task, trigger, targets, command_mode)
            return True, ""
        page = self._page_for(site)
        if page is None:
            msg = f"未知站点：{site}"
            self._record_instant_fail(task, trigger, msg)
            return False, msg
        if page.is_busy():
            msg = "该站点正在执行其他任务，请稍后再试"
            self._record_instant_fail(task, trigger, msg)
            return False, msg
        if not self._has_logged_in(site):
            msg = "该站点没有已登录账号，请先完成登录"
            self._record_instant_fail(task, trigger, msg)
            return False, msg
        self._start_run(task, trigger, [page], command_mode)
        return True, ""

    def run_quick_all(self, trigger: str = "manual", name: str = "一键签到已登录账号", command_mode: str = "default") -> tuple[bool, str]:
        """侧边栏 / 首页「一键签到已登录账号」或开机自动签到：对所有已登录站点执行."""
        if self._busy:
            return False, "已有任务正在执行，请稍后重试"
        targets = [p for p in self._site_pages() if self._has_logged_in(p.site_id) and not p.is_busy()]
        if not targets:
            if trigger == "startup":
                return False, ""
            msg = "当前没有已登录账号（或相关站点正在处理其他任务）"
            task = {"id": "", "name": str(name), "site": "all"}
            self._record_instant_fail(task, trigger, msg)
            return False, msg
        task = {"id": "", "name": str(name), "site": "all", "command_mode": command_mode}
        self._start_run(task, trigger, targets, command_mode)
        return True, ""

    # ------------------------------------------------------------------ 执行流程
    def _record_instant_fail(self, task: dict, trigger: str, message: str) -> dict:
        site = str(task.get("site") or "all")
        stamp = now_text()
        rec = runtime.runs().add({
            "task_id": str(task.get("id") or ""),
            "name": str(task.get("name") or short_site_label(site)),
            "site": site,
            "app_name": short_site_label(site),
            "trigger": trigger,
            "started_at": stamp,
            "finished_at": stamp,
            "duration_ms": 0,
            "status": "fail",
            "ok": False,
            "summary": message,
            "details": [],
            "error": message,
        })
        self.run_recorded.emit(dict(rec))
        self.run_finished.emit(dict(rec))
        return rec

    def _start_run(self, task: dict, trigger: str, targets: list, command_mode: str) -> None:
        self._busy = True
        self._run_started_mono = time.monotonic()
        self._run_targets_count = len(targets)
        site = str(task.get("site") or "all")
        record = runtime.runs().add({
            "task_id": str(task.get("id") or ""),
            "name": str(task.get("name") or short_site_label(site)),
            "site": site,
            "app_name": short_site_label(site),
            "trigger": trigger,
            "started_at": now_text(),
            "status": "running",
            "ok": None,
            "summary": f"正在执行（共 {len(targets)} 个站点）...",
            "details": [{
                "site": p.site_id,
                "name": getattr(p, "page_title", "") or short_site_label(p.site_id),
                "ok": None,
                "message": "等待执行",
            } for p in targets],
            "error": "",
        })
        self._run_id = record["id"]
        self._timeout_timer.start()
        self.run_recorded.emit(dict(record))
        QTimer.singleShot(0, lambda: self._run_step(record["id"], targets, 0, [], command_mode))

    def _run_step(self, record_id: str, targets: list, index: int, details: list, command_mode: str) -> None:
        rec = runtime.runs().get(record_id)
        if rec is None or rec.get("status") != "running":
            return
        if index >= len(targets):
            self._finish_run(record_id, details)
            return
        page = targets[index]
        site = page.site_id
        label = getattr(page, "page_title", "") or short_site_label(site)
        command = page.default_command() if command_mode == "default" else page.auto_command()
        state = {"done": False}

        def on_finished(summary: str) -> None:
            if state["done"]:
                return
            state["done"] = True
            text = str(summary or "")
            details.append({
                "site": site,
                "name": label,
                "ok": failed_count(text) == 0,
                "message": text,
            })
            self._touch_progress(record_id, targets, index, details)
            QTimer.singleShot(0, lambda: self._run_step(record_id, targets, index + 1, details, command_mode))

        try:
            page.run_command(command, on_finished=on_finished)
        except Exception as exc:  # noqa: BLE001
            on_finished(f"执行异常：{exc}")
            return
        if not state["done"] and not page.is_busy():
            # run_command 提前返回（例如命令不存在、页面状态刚变化、账号刚好失效）
            on_finished("未能启动：页面正在忙或该站点没有已登录账号")

    def _touch_progress(self, record_id: str, targets: list, index: int, details: list) -> None:
        """实时把已完成的站点结果写进运行记录，运行日志详情里可以看到进度."""
        pending = []
        for page in targets[index + 1:]:
            pending.append({
                "site": page.site_id,
                "name": getattr(page, "page_title", "") or short_site_label(page.site_id),
                "ok": None,
                "message": "等待执行",
            })
        rec = runtime.runs().update(record_id, details=details + pending)
        if rec is not None:
            self.run_recorded.emit(dict(rec))

    def _finish_run(self, record_id: str, details: list) -> None:
        self._timeout_timer.stop()
        ok_count = sum(1 for d in details if d.get("ok"))
        fail_count = sum(1 for d in details if d.get("ok") is False)
        ok = bool(details) and fail_count == 0
        if len(details) == 1:
            summary = str(details[0].get("message") or ("执行成功" if ok else "执行失败"))
        else:
            summary = f"{ok_count} 个站点成功，{fail_count} 个失败"
        duration_ms = int((time.monotonic() - self._run_started_mono) * 1000)
        updated = runtime.runs().update(
            record_id,
            status="ok" if ok else "fail",
            ok=ok,
            finished_at=now_text(),
            duration_ms=duration_ms,
            summary=summary,
            details=details,
        )
        task_id = str((updated or {}).get("task_id") or "")
        if task_id:
            try:
                runtime.tasks().set_run_result(task_id, "ok" if ok else "fail")
            except Exception:
                pass
        self._busy = False
        self._run_id = ""
        if updated is not None:
            self.run_recorded.emit(dict(updated))
            self.run_finished.emit(dict(updated))

    def _on_timeout(self) -> None:
        if not self._busy or not self._run_id:
            return
        record_id = self._run_id
        rec = runtime.runs().get(record_id)
        details = list((rec or {}).get("details") or [])
        for item in details:
            if item.get("ok") is None:
                item["ok"] = False
                if item.get("message") == "等待执行":
                    item["message"] = "执行超时"
        if rec is not None:
            updated = runtime.runs().update(
                record_id,
                status="fail",
                ok=False,
                finished_at=now_text(),
                duration_ms=int((time.monotonic() - self._run_started_mono) * 1000),
                summary="执行超时（超过 15 分钟未结束）",
                details=details,
                error="执行超时",
            )
            task_id = str(rec.get("task_id") or "")
            if task_id:
                try:
                    runtime.tasks().set_run_result(task_id, "fail")
                except Exception:
                    pass
            if updated is not None:
                self.run_recorded.emit(dict(updated))
                self.run_finished.emit(dict(updated))
        self._busy = False
        self._run_id = ""
