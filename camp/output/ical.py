"""生成可导入手机系统日历的 iCalendar (.ics) 文件."""

from __future__ import annotations

import re
import unicodedata
from datetime import date, datetime, timedelta, timezone

from camp.data import agenda

TZID = "Asia/Shanghai"


def _escape(text: object) -> str:
    value = str(text or "")
    value = value.replace("\\", "\\\\")
    value = value.replace(";", "\\;")
    value = value.replace(",", "\\,")
    value = value.replace("\r\n", "\n").replace("\r", "\n")
    return value.replace("\n", "\\n")


def _fold(line: str) -> str:
    """按 RFC 5545 折行, 每行不超过 75 字节, 续行以一个空格开头."""
    if len(line.encode("utf-8")) <= 75:
        return line
    chunks: list[str] = []
    current = ""
    limit = 75
    for char in line:
        candidate = current + char
        if len(candidate.encode("utf-8")) > limit:
            chunks.append(current)
            current = char
            limit = 74
        else:
            current = candidate
    chunks.append(current)
    return "\r\n ".join(chunks)


def _local_dt(day: date, hhmm: str) -> datetime:
    return datetime.strptime(f"{day:%Y-%m-%d} {hhmm.strip()}", "%Y-%m-%d %H:%M")


def _stamp(value: datetime) -> str:
    return value.strftime("%Y%m%dT%H%M%S")


def _display_width(text: str) -> int:
    return sum(2 if unicodedata.east_asian_width(ch) in "WF" else 1 for ch in text)


def _compact_place(place: str, max_width: int = 12) -> str:
    """压缩地点, 让手机小组件单行能同时放下标题和教师."""
    tokens = place.split()
    if not tokens:
        return ""
    if len(tokens) > 1:
        chosen: list[str] = []
        used = 0
        for token in tokens:
            width = _display_width(token)
            if chosen and used + width > max_width:
                break
            chosen.append(token)
            used += width
        compact = "".join(chosen)
        if compact:
            return compact
    compact = "".join(tokens)
    if _display_width(compact) <= max_width:
        return compact
    result = ""
    used = 0
    for ch in compact:
        width = _display_width(ch)
        if used + width > max_width:
            break
        result += ch
        used += width
    return result


def _summary_text(place: str, title: str, label: str, max_width: int = 46) -> str:
    """拼接小组件单行文本: 地点 > 事件 > 教师/座位.

    小组件左侧已显示时间, 右侧空间有限; 标题过长时保留课程名和括号里的实训说明,
    避免把地点和教师挤掉.
    """
    def build(parts: list[str]) -> str:
        # 只用空格隔开, 开头留两个空格让小组件左侧时间和右侧内容也有间隔.
        return "  " + "  ".join(part for part in parts if part)

    parts = [part for part in (place, title, label) if part]
    text = build(parts)
    if _display_width(text) <= max_width:
        return text
    match = re.search(r"[（(][^）)]*[）)]", title)
    tokens = title.split()
    if match and tokens:
        short_title = tokens[0] + match.group(0)
        candidate = build([place, short_title, label])
        if _display_width(candidate) <= max_width:
            return candidate
    return text


def _event_lines(event: dict, day: date) -> list[str]:
    event_id = event.get("id") or 0
    title = event.get("title") or "未命名日程"
    start_text = str(event.get("start") or "").strip()
    end_text = str(event.get("end") or "").strip()
    if not start_text:
        return []

    start_dt = _local_dt(day, start_text)
    if end_text:
        end_dt = _local_dt(day, end_text)
        if end_dt <= start_dt:
            end_dt += timedelta(days=1)
    else:
        end_dt = start_dt + timedelta(hours=1)

    uid = f"camp-{event_id}-{day:%Y%m%d}-{start_dt:%H%M}@camp.local"
    # 小组件左侧显示时间; SUMMARY 按 地点 > 事件 > 教师/座位 拼成单行.
    place = str(event.get("place") or "").strip()
    compact_place = _compact_place(place) if place else ""
    label = str(event.get("teacher") or event.get("extra") or "").strip()
    summary = _summary_text(compact_place, str(title), label)
    lines = [
        "BEGIN:VEVENT",
        f"UID:{uid}",
        f"DTSTAMP:{datetime.now(timezone.utc):%Y%m%dT%H%M%SZ}",
        f"DTSTART;TZID={TZID}:{_stamp(start_dt)}",
        f"DTEND;TZID={TZID}:{_stamp(end_dt)}",
        f"SUMMARY:{_escape(summary)}",
    ]
    if event.get("place"):
        lines.append(f"LOCATION:{_escape(event['place'])}")

    desc: list[str] = []
    if event.get("teacher"):
        desc.append(f"教师: {event['teacher']}")
    if event.get("extra"):
        desc.append(f"座位/人员: {event['extra']}")
    if event.get("note"):
        desc.append(f"备注: {event['note']}")
    if desc:
        lines.append(f"DESCRIPTION:{_escape(chr(10).join(desc))}")
    lines.append("END:VEVENT")
    return lines


def _header_lines(title: str) -> list[str]:
    return [
        "BEGIN:VCALENDAR",
        "VERSION:2.0",
        "PRODID:-//camp//agenda//ZH",
        "CALSCALE:GREGORIAN",
        "METHOD:PUBLISH",
        f"X-WR-CALNAME:{_escape(title)}",
        f"X-WR-TIMEZONE:{TZID}",
        "BEGIN:VTIMEZONE",
        f"TZID:{TZID}",
        "BEGIN:STANDARD",
        "DTSTART:19700101T000000",
        "TZOFFSETFROM:+0800",
        "TZOFFSETTO:+0800",
        "TZNAME:CST",
        "END:STANDARD",
        "END:VTIMEZONE",
    ]


def _finish(lines: list[str]) -> str:
    return "\r\n".join(_fold(line) for line in lines) + "\r\n"


def render_ics(data: dict, start: date, days: int = 1, title: str = "日程") -> str:
    """把 start 起 days 天内的日程渲染成 iCalendar 文本."""
    count = max(1, int(days))
    end = start + timedelta(days=count - 1)
    span = f"{start:%Y-%m-%d}" if count == 1 else f"{start:%Y-%m-%d} ~ {end:%Y-%m-%d}"

    lines = _header_lines(f"{title} {span}")
    for offset in range(count):
        day = start + timedelta(days=offset)
        for event in agenda.events_on(data, day):
            lines.extend(_event_lines(event, day))
    lines.append("END:VCALENDAR")
    return _finish(lines)


def render_event_ics(event: dict, day: date) -> tuple[str, str] | None:
    """把某天发生的一条日程渲染成单事件 .ics, 返回 (文件名, 文本)."""
    lines = _event_lines(event, day)
    if not lines:
        return None
    event_id = event.get("id") or 0
    start_text = str(event.get("start") or "").strip()
    start_dt = _local_dt(day, start_text)
    name = f"camp-{event_id}-{day:%Y%m%d}-{start_dt:%H%M}.ics"
    full = _header_lines("校园日程") + lines + ["END:VCALENDAR"]
    return name, _finish(full)


def safe_filename(text: str) -> str:
    return re.sub(r'[\\/:*?"<>|]+', "_", text).strip() or "日程"
