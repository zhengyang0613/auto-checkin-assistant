"""运行日志存储（data/run_history.json）.

每条记录对应一次「计划任务」或「手动一键签到」的执行：

  id            记录 ID（r-xxxxxxxxxx）
  task_id       来源任务 ID（手动快捷签到为空）
  name          任务 / 操作名称
  site          目标站点 ID，或 "all"
  app_name      目标显示名（站点名称 / 全部已登录站点）
  trigger       "schedule" 计划触发 / "manual" 手动运行 / "startup" 开机自动签到
  started_at    开始时间 "YYYY-MM-DD HH:MM:SS"
  finished_at   结束时间
  duration_ms   耗时（毫秒）
  status        "running" | "ok" | "fail"
  ok            True / False / None（运行中）
  summary       一句话结果摘要（单站点=页面状态文案；多站点=「x 个站点成功，y 个失败」）
  details       [{"site","name","ok","message"}] 每个站点的执行结果
  error         启动失败时的错误原因
"""

from __future__ import annotations

import copy
import json
import uuid
from datetime import datetime, timedelta
from pathlib import Path

MAX_RECORDS = 500

TRIGGER_LABELS = {"schedule": "计划", "manual": "手动", "startup": "开机"}


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def trigger_label(trigger: str) -> str:
    key = str(trigger or "manual")
    return TRIGGER_LABELS.get(key, key)


def trigger_text(record: dict) -> str:
    """日志列表「触发方式」列文案，例如 [计划] WorkBuddy 每日签到 / [手动] 一键签到."""
    return f"[{trigger_label(record.get('trigger') or 'manual')}] {record.get('name') or ''}".strip()


def format_display_time(text: str) -> str:
    """把 'YYYY-MM-DD HH:MM:SS' 显示为 今天 14:30 / 昨天 09:05 / 12-30 08:00."""
    raw = str(text or "").strip()
    if not raw:
        return "—"
    try:
        moment = datetime.strptime(raw[:19], "%Y-%m-%d %H:%M:%S")
    except ValueError:
        try:
            moment = datetime.strptime(raw[:16], "%Y-%m-%d %H:%M")
        except ValueError:
            return raw
    today = datetime.now().date()
    day = moment.date()
    if day == today:
        return f"今天 {moment.strftime('%H:%M')}"
    if day == today - timedelta(days=1):
        return f"昨天 {moment.strftime('%H:%M')}"
    if day.year == today.year:
        return moment.strftime("%m-%d %H:%M")
    return moment.strftime("%Y-%m-%d %H:%M")


def format_duration(ms) -> str:
    try:
        value = int(ms or 0)
    except (TypeError, ValueError):
        return "—"
    if value <= 0:
        return "—"
    if value < 1000:
        return f"{value} 毫秒"
    seconds = value / 1000
    if seconds < 60:
        return f"{seconds:.1f} 秒"
    minutes, sec = divmod(int(seconds), 60)
    return f"{minutes} 分 {sec} 秒"


class RunStore:
    """run_history.json 读写；最新记录排在最前，最多保留 MAX_RECORDS 条."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.records: list[dict] = []
        self.load()

    # ------------------------------------------------------------- 持久化
    def load(self) -> None:
        self.records = []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        items = raw.get("records") if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            return
        for item in items:
            if isinstance(item, dict) and item.get("id"):
                self.records.append(item)
        self.records = self.records[:MAX_RECORDS]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "records": self.records}
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # ------------------------------------------------------------- 查询
    def list(self) -> list[dict]:
        return copy.deepcopy(self.records)

    def get(self, record_id: str) -> dict | None:
        for rec in self.records:
            if rec.get("id") == record_id:
                return copy.deepcopy(rec)
        return None

    def stats(self) -> dict:
        total = len(self.records)
        ok = sum(1 for r in self.records if r.get("status") == "ok")
        fail = sum(1 for r in self.records if r.get("status") == "fail")
        running = sum(1 for r in self.records if r.get("status") == "running")
        return {"total": total, "ok": ok, "fail": fail, "running": running}

    # ------------------------------------------------------------- 写入
    def add(self, record: dict) -> dict:
        rec = {
            "id": "r-" + uuid.uuid4().hex[:10],
            "task_id": "",
            "name": "",
            "site": "",
            "app_name": "",
            "trigger": "manual",
            "started_at": now_text(),
            "finished_at": "",
            "duration_ms": 0,
            "status": "running",
            "ok": None,
            "summary": "",
            "details": [],
            "error": "",
        }
        rec.update({k: v for k, v in record.items() if k != "id"})
        self.records.insert(0, rec)
        if len(self.records) > MAX_RECORDS:
            del self.records[MAX_RECORDS:]
        self.save()
        return copy.deepcopy(rec)

    def update(self, record_id: str, **fields) -> dict | None:
        for rec in self.records:
            if rec.get("id") == record_id:
                rec.update(fields)
                self.save()
                return copy.deepcopy(rec)
        return None

    def clear(self) -> int:
        count = len(self.records)
        self.records = []
        self.save()
        return count
