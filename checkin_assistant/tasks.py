"""定时任务模型与存储（data/tasks.json）.

计划任务字段：
  id            任务 ID（t-xxxxxxxxxx）
  name          任务名称（显示在「计划任务」「运行日志」）
  site          目标站点 ID；"all" 表示全部已登录站点（一键签到）
  enabled       是否启用（界面开关）
  schedule      {"mode": "daily" | "weekly" | "monthly", "time": "HH:MM",
                 "weekdays": [0-6],      # weekly 时有效，0=周一 … 6=周日
                 "days": [1-31]}         # monthly 时有效
  last_slot     最近一次已触发的计划槽位（"YYYY-MM-DD HH:MM"），用来防止同一分钟重复触发
  last_run_at   最近一次执行开始时间
  last_status   最近一次执行结果（running / ok / fail）
"""

from __future__ import annotations

import copy
import json
import re
import uuid
from datetime import datetime, timedelta
from pathlib import Path

WEEKDAY_NAMES = ("周一", "周二", "周三", "周四", "周五", "周六", "周日")
MODE_NAMES = {"daily": "每天", "weekly": "每周", "monthly": "每月"}
VALID_MODES = tuple(MODE_NAMES.keys())


def new_task_id() -> str:
    return "t-" + uuid.uuid4().hex[:10]


def parse_time(text: str) -> tuple[int, int]:
    match = re.match(r"^(\d{1,2}):(\d{2})$", str(text or "").strip())
    if not match:
        return 8, 0
    hour, minute = int(match.group(1)), int(match.group(2))
    if not (0 <= hour <= 23 and 0 <= minute <= 59):
        return 8, 0
    return hour, minute


def normalize_schedule(raw: dict | None) -> dict:
    raw = raw if isinstance(raw, dict) else {}
    mode = str(raw.get("mode") or "daily").lower()
    if mode not in VALID_MODES:
        mode = "daily"
    hour, minute = parse_time(raw.get("time") or "08:00")
    schedule: dict = {"mode": mode, "time": f"{hour:02d}:{minute:02d}"}
    if mode == "weekly":
        weekdays: set[int] = set()
        for item in raw.get("weekdays") or []:
            try:
                num = int(item)
            except (TypeError, ValueError):
                continue
            if 0 <= num <= 6:
                weekdays.add(num)
        schedule["weekdays"] = sorted(weekdays) or [0, 1, 2, 3, 4]
    elif mode == "monthly":
        days: set[int] = set()
        for item in raw.get("days") or []:
            try:
                num = int(item)
            except (TypeError, ValueError):
                continue
            if 1 <= num <= 31:
                days.add(num)
        schedule["days"] = sorted(days) or [1]
    return schedule


def describe_schedule(schedule: dict | None) -> str:
    sched = normalize_schedule(schedule)
    at = sched["time"]
    mode = sched["mode"]
    if mode == "daily":
        return f"每天的 {at} 执行"
    if mode == "weekly":
        days = sched.get("weekdays") or []
        if days == [0, 1, 2, 3, 4]:
            label = "周一、周二、周三、周四、周五"
        elif days == [0, 1, 2, 3, 4, 5, 6]:
            label = "周一、周二、周三、周四、周五、周六、周日"
        else:
            label = "、".join(WEEKDAY_NAMES[d] for d in days)
        return f"每{label} 的 {at} 执行"
    days = sched.get("days") or []
    if days == list(range(1, 32)):
        return f"每天的 {at} 执行"
    day_label = "、".join(str(d) for d in days) + " 日"
    return f"每月 {day_label} 的 {at} 执行"


def describe_schedule_short(schedule: dict | None) -> str:
    """列表里用的紧凑描述：每天 08:00 / 每周一、三、五 09:30 / 每月 1、15 日 20:00."""
    sched = normalize_schedule(schedule)
    at = sched["time"]
    mode = sched["mode"]
    if mode == "daily":
        return f"每天 {at}"
    if mode == "weekly":
        days = sched.get("weekdays") or []
        if days == [0, 1, 2, 3, 4, 5, 6]:
            return f"每天 {at}"
        if days == [0, 1, 2, 3, 4]:
            return f"工作日 {at}"
        names = "、".join(WEEKDAY_NAMES[d].replace("周", "") for d in days)
        return f"每周{names} {at}"
    days = sched.get("days") or []
    if days == list(range(1, 32)):
        return f"每天 {at}"
    return f"每月 {'、'.join(str(d) for d in days)} 日 {at}"


def slot_key(schedule: dict | None, now: datetime) -> str:
    return f"{now.strftime('%Y-%m-%d')} {normalize_schedule(schedule)['time']}"


def is_due(schedule: dict | None, now: datetime) -> bool:
    sched = normalize_schedule(schedule)
    hour, minute = parse_time(sched["time"])
    if (now.hour, now.minute) != (hour, minute):
        return False
    if sched["mode"] == "weekly":
        return now.weekday() in (sched.get("weekdays") or [])
    if sched["mode"] == "monthly":
        return now.day in (sched.get("days") or [])
    return True


def next_run(schedule: dict | None, now: datetime | None = None) -> datetime | None:
    """按规则计算下一次执行时间（最多向后找 366 天）."""
    sched = normalize_schedule(schedule)
    now = now or datetime.now()
    hour, minute = parse_time(sched["time"])
    mode = sched["mode"]
    for offset in range(0, 367):
        day = (now + timedelta(days=offset)).date()
        if mode == "weekly" and day.weekday() not in (sched.get("weekdays") or []):
            continue
        if mode == "monthly" and day.day not in (sched.get("days") or []):
            continue
        candidate = datetime(day.year, day.month, day.day, hour, minute)
        if candidate > now:
            return candidate
    return None


def describe_next_run(schedule: dict | None, now: datetime | None = None) -> str:
    now = now or datetime.now()
    target = next_run(schedule, now)
    if target is None:
        return ""
    delta_days = (target.date() - now.date()).days
    day_text = "今天" if delta_days == 0 else "明天" if delta_days == 1 else target.strftime("%m-%d") if target.year == now.year else target.strftime("%Y-%m-%d")
    return f"{day_text} {target.strftime('%H:%M')}"


def site_label(site: str) -> str:
    if site == "all":
        return "全部站点（一键签到已登录账号）"
    from .sites import SITES  # 延迟导入避免循环依赖
    return str(SITES.get(site, {}).get("name") or site)


def short_site_label(site: str) -> str:
    if site == "all":
        return "全部已登录站点"
    from .sites import SITES
    return str(SITES.get(site, {}).get("name") or site)


def make_task(
    name: str,
    site: str,
    schedule: dict | None = None,
    enabled: bool = True,
    task_id: str | None = None,
) -> dict:
    return {
        "id": task_id or new_task_id(),
        "name": str(name or "").strip() or short_site_label(site),
        "site": str(site or "all"),
        "enabled": bool(enabled),
        "schedule": normalize_schedule(schedule),
        "created_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "last_slot": "",
        "last_run_at": "",
        "last_status": "",
    }


class TaskStore:
    """tasks.json 读写；变更即时落盘."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.tasks: list[dict] = []
        self.load()

    # ------------------------------------------------------------- 持久化
    def load(self) -> None:
        self.tasks = []
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        items = raw.get("tasks") if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            return
        for item in items:
            if not isinstance(item, dict):
                continue
            task = self._sanitize(item)
            if task is not None:
                self.tasks.append(task)

    @staticmethod
    def _sanitize(item: dict) -> dict | None:
        task_id = str(item.get("id") or "").strip()
        if not task_id:
            task_id = new_task_id()
        site = str(item.get("site") or "all").strip() or "all"
        task = {
            "id": task_id,
            "name": str(item.get("name") or "").strip() or short_site_label(site),
            "site": site,
            "enabled": bool(item.get("enabled", True)),
            "schedule": normalize_schedule(item.get("schedule")),
            "created_at": str(item.get("created_at") or datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            "last_slot": str(item.get("last_slot") or ""),
            "last_run_at": str(item.get("last_run_at") or ""),
            "last_status": str(item.get("last_status") or ""),
        }
        return task

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "tasks": self.tasks}
        self.path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    # ------------------------------------------------------------- 查询
    def all(self) -> list[dict]:
        return copy.deepcopy(self.tasks)

    def get(self, task_id: str) -> dict | None:
        for task in self.tasks:
            if task["id"] == task_id:
                return copy.deepcopy(task)
        return None

    def count(self) -> tuple[int, int]:
        total = len(self.tasks)
        enabled = sum(1 for t in self.tasks if t.get("enabled"))
        return total, enabled

    # ------------------------------------------------------------- 增删改
    def add(self, name: str, site: str, schedule: dict | None, enabled: bool = True) -> dict:
        task = make_task(name, site, schedule, enabled)
        self.tasks.append(task)
        self.save()
        return copy.deepcopy(task)

    def update(self, task_id: str, **fields) -> dict | None:
        for task in self.tasks:
            if task["id"] != task_id:
                continue
            if "name" in fields:
                name = str(fields["name"] or "").strip()
                task["name"] = name or short_site_label(task["site"])
            if "site" in fields and fields["site"]:
                task["site"] = str(fields["site"])
            if "schedule" in fields:
                task["schedule"] = normalize_schedule(fields["schedule"])
            if "enabled" in fields:
                task["enabled"] = bool(fields["enabled"])
            self.save()
            return copy.deepcopy(task)
        return None

    def delete(self, task_id: str) -> bool:
        before = len(self.tasks)
        self.tasks = [t for t in self.tasks if t["id"] != task_id]
        if len(self.tasks) != before:
            self.save()
            return True
        return False

    def set_enabled(self, task_id: str, enabled: bool) -> None:
        self.update(task_id, enabled=enabled)

    # ------------------------------------------------------------- 调度记录
    def mark_slot(self, task_id: str, slot: str, status: str = "running") -> None:
        for task in self.tasks:
            if task["id"] == task_id:
                task["last_slot"] = slot
                task["last_run_at"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
                task["last_status"] = status
                self.save()
                return

    def set_run_result(self, task_id: str, status: str) -> None:
        for task in self.tasks:
            if task["id"] == task_id:
                task["last_status"] = status
                self.save()
                return

    # ------------------------------------------------------------- 迁移旧配置
    def migrate_from_settings(self, settings) -> int:
        """首次升级时，把旧版「设置 → 每日定时」中启用的站点导入为每天定时任务."""
        if self.tasks or settings is None:
            return 0
        created = 0
        from .sites import SITES
        for site in SITES:
            try:
                enabled, when = settings.schedule(site)
            except Exception:
                continue
            if enabled:
                self.add(short_site_label(site), site, {"mode": "daily", "time": when}, True)
                created += 1
        return created
