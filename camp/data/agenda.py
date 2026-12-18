"""日程表: 一次性事件 + 每周重复的课程.

存储: $CAMP_HOME/data/calendar.json (默认在仓库根目录 data/calendar.json)

事件两种形态:
    一次性   {"date": "2026-12-13", "start": "22:00", "end": null, ...}
    每周     {"weekday": 1, "weeks": [1,2,...], "start": "08:00", ...}

学期起始日优先读 config/semester.json, 缺失时用 calendar.json 自身的 semester_start 兜底.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path

from camp.data import semester
from camp.config import DATA_DIR

PATH = DATA_DIR / "calendar.json"
WEEKDAY_NAMES = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

WEEKDAY_ALIASES = {
    "1": 1, "一": 1, "周一": 1, "星期一": 1,
    "2": 2, "二": 2, "周二": 2, "星期二": 2,
    "3": 3, "三": 3, "周三": 3, "星期三": 3,
    "4": 4, "四": 4, "周四": 4, "星期四": 4,
    "5": 5, "五": 5, "周五": 5, "星期五": 5,
    "6": 6, "六": 6, "周六": 6, "星期六": 6,
    "7": 7, "日": 7, "天": 7, "周日": 7, "周天": 7, "星期日": 7,
}


def load() -> dict:
    if not PATH.exists():
        return {"version": 1, "semester_start": semester.start().isoformat(), "events": []}
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
    except Exception:
        return {"version": 1, "semester_start": semester.start().isoformat(), "events": []}
    data.setdefault("version", 1)
    data.setdefault("semester_start", semester.start().isoformat())
    data.setdefault("events", [])
    return data


def save(data: dict) -> Path:
    PATH.parent.mkdir(parents=True, exist_ok=True)
    PATH.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return PATH


def parse_time(text: str) -> tuple[str, str | None]:
    """'08:00' 或 '08:00-09:40'."""
    text = text.strip().replace("~", "-").replace("—", "-")
    if "-" in text:
        start, end = text.split("-", 1)
        return start.strip(), end.strip()
    return text, None


def parse_weeks(text: str) -> list[int]:
    """'1-16' / '1-8,10-16' / '1-16单'."""
    text = text.strip().replace("，", ",").replace("周", "")
    odd = "单" in text
    even = "双" in text
    text = text.replace("单", "").replace("双", "").strip()
    weeks: set[int] = set()
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            try:
                lo, hi = part.split("-", 1)
                weeks.update(range(int(lo), int(hi) + 1))
            except ValueError:
                continue
        elif part.isdigit():
            weeks.add(int(part))
    if odd:
        weeks = {w for w in weeks if w % 2 == 1}
    elif even:
        weeks = {w for w in weeks if w % 2 == 0}
    return sorted(weeks)


def parse_weekday(value: str) -> int | None:
    return WEEKDAY_ALIASES.get(value.strip())


def semester_start(data: dict) -> date:
    """以 config/semester.json 为准, calendar.json 里的字段只作 fallback."""
    try:
        return semester.start()
    except Exception:
        raw = data.get("semester_start")
        if not raw:
            raise RuntimeError(
                "缺少学期开始日期: 检查 config/semester.json 或 data/calendar.json 的 semester_start"
            )
        return datetime.strptime(raw, "%Y-%m-%d").date()


def week_number(data: dict, day: date) -> int | None:
    start = semester_start(data)
    if day < start:
        return None
    return (day - start).days // 7 + 1


def next_id(data: dict) -> int:
    return max((e.get("id") or 0 for e in data["events"]), default=0) + 1


def add_event(data: dict, **fields) -> dict:
    event = {"id": next_id(data), **fields}
    data["events"].append(event)
    return event


def remove_event(data: dict, event_id: int) -> dict | None:
    for event in data["events"]:
        if event.get("id") == event_id:
            data["events"].remove(event)
            return event
    return None


def find_event(data: dict, event_id: int) -> dict | None:
    for event in data["events"]:
        if event.get("id") == event_id:
            return event
    return None


def skip_weeks(event: dict, weeks: list[int]) -> list[int]:
    """给事件追加要跳过的周次, 返回去重后的 skip_weeks."""
    current = list(event.get("skip_weeks") or [])
    for week in weeks:
        if week not in current:
            current.append(week)
    event["skip_weeks"] = sorted(current)
    return event["skip_weeks"]


def skip_dates(event: dict, dates: list[str]) -> list[str]:
    """给事件追加要跳过的日期, 返回去重后的 skip_dates."""
    current = list(event.get("skip_dates") or [])
    for day in dates:
        if day not in current:
            current.append(day)
    event["skip_dates"] = sorted(current)
    return event["skip_dates"]


def set_paused(event: dict, paused: bool) -> None:
    if paused:
        event["paused"] = True
    else:
        event.pop("paused", None)


def occurs(event: dict, day: date, week: int | None) -> bool:
    """判断某事件是否在某天发生. paused / skip_weeks / skip_dates 优先级最高."""
    if event.get("paused"):
        return False
    skip_dates = event.get("skip_dates") or []
    if skip_dates and day.isoformat() in skip_dates:
        return False
    if event.get("date"):
        return event["date"] == day.isoformat()
    weekday = event.get("weekday")
    if weekday is None or week is None:
        return False
    if int(weekday) != day.isoweekday():
        return False
    if week in (event.get("skip_weeks") or []):
        return False
    weeks = event.get("weeks") or []
    return week in weeks


def events_on(data: dict, day: date) -> list[dict]:
    week = week_number(data, day)
    found = [e for e in data["events"] if occurs(e, day, week)]
    return sorted(found, key=lambda e: (e.get("start") or "99:99", e.get("title") or ""))


def _span(event: dict) -> str:
    start = event.get("start") or ""
    end = event.get("end")
    return f"{start}-{end}" if end else start


def _label(event: dict) -> str:
    """人员栏: 课程用教师, 考试用座位."""
    if event.get("teacher"):
        return event["teacher"]
    if event.get("extra"):
        return event["extra"]
    return ""


def _line(event: dict) -> str:
    """#id 时间 名称 地点 教师/座位 (没有的字段跳过)."""
    parts = [f"#{event.get('id', '?')}", f"{_span(event):<12}", event.get("title") or ""]
    if event.get("place"):
        parts.append(event["place"])
    label = _label(event)
    if label:
        parts.append(label)
    if event.get("note"):
        parts.append(f"({event['note']})")
    return "  ".join(p for p in parts if p)


def day_events(data: dict, day: date) -> list[dict]:
    return events_on(data, day)


def render_day(data: dict, day: date, show_week: bool = True) -> str:
    week = week_number(data, day)
    head = f"{day.strftime('%Y-%m-%d')} {WEEKDAY_NAMES[day.weekday()]}"
    if show_week and week:
        head += f"  第 {week} 周"
    rows = [head]
    events = events_on(data, day)
    if not events:
        rows.append("  (空)")
    for event in events:
        rows.append("  " + _line(event))
    return "\n".join(rows)


def week_bounds(anchor: date) -> tuple[date, date]:
    monday = anchor - timedelta(days=anchor.weekday())
    return monday, monday + timedelta(days=6)


def render_week(data: dict, anchor: date | None = None) -> str:
    anchor = anchor or date.today()
    monday, sunday = week_bounds(anchor)
    week = week_number(data, anchor)
    span = f"{monday.strftime('%Y-%m-%d')} ~ {sunday.strftime('%Y-%m-%d')}"
    title = f"第 {week} 周  {span}" if week else span
    rows = [title]
    for offset in range(7):
        day = monday + timedelta(days=offset)
        rows.append("")
        rows.append(render_day(data, day, show_week=False))
    return "\n".join(rows)


def render_range(data: dict, start: date, end: date) -> str:
    rows = []
    day = start
    while day <= end:
        events = events_on(data, day)
        if events:
            rows.append(render_day(data, day))
            rows.append("")
        day += timedelta(days=1)
    return "\n".join(rows).rstrip() or "这段时间没有安排"


def _week_title(data: dict, anchor: date) -> str:
    week = week_number(data, anchor)
    monday, sunday = week_bounds(anchor)
    span = f"{monday.strftime('%Y-%m-%d')} ~ {sunday.strftime('%Y-%m-%d')}"
    return f"第 {week} 周 · {span}" if week else span


def render_markdown(data: dict, anchor: date | None = None) -> str:
    anchor = anchor or date.today()
    monday, _ = week_bounds(anchor)
    week = week_number(data, anchor)
    lines = [
        "# 本周日程",
        "",
        f"> {_week_title(data, anchor)}",
        "",
    ]
    for offset in range(7):
        day = monday + timedelta(days=offset)
        lines.append(f"## {day.strftime('%Y-%m-%d')} {WEEKDAY_NAMES[day.weekday()]}")
        lines.append("")
        events = events_on(data, day)
        if not events:
            lines += ["无安排", ""]
            continue
        lines += ["| 时间 | 名称 | 地点 | 教师 / 座位 |", "|---|---|---|---|"]
        for event in events:
            lines.append(
                f"| {_span(event)} | {event.get('title') or ''} | "
                f"{event.get('place') or ''} | {_label(event)} |"
            )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def _days_range(start: date, days: int) -> list[date]:
    count = max(1, int(days))
    return [start + timedelta(days=i) for i in range(count)]


def range_span(start: date, days: int) -> str:
    count = max(1, int(days))
    end = start + timedelta(days=count - 1)
    return f"{start:%Y-%m-%d}" if count == 1 else f"{start:%Y-%m-%d} ~ {end:%Y-%m-%d}"


def render_days_markdown(data: dict, start: date, days: int = 1, title: str = "日程") -> str:
    """任意天数日程 markdown, 以天为单位逐日分节."""
    count = max(1, int(days))
    span = range_span(start, count)
    lines = [f"# {title}", "", f"> {span} · 共 {count} 天", ""]
    for day in _days_range(start, count):
        lines.append(f"## {day:%Y-%m-%d} {WEEKDAY_NAMES[day.weekday()]}")
        lines.append("")
        events = events_on(data, day)
        if not events:
            lines += ["无安排", ""]
            continue
        lines += ["| 时间 | 名称 | 地点 | 教师 / 座位 |", "|---|---|---|---|"]
        for event in events:
            lines.append(
                f"| {_span(event)} | {event.get('title') or ''} | "
                f"{event.get('place') or ''} | {_label(event)} |"
            )
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"
