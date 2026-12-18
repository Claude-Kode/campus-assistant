"""学期课表: 教务理论课 + 实践教学实验课, 合并成一张周表.

网格按节次分组 (1-2 / 3-4 / 5-6 / 7-8 / 9-10 / 11-12), 列是周一到周日.
同一个格子里可以有多门课 (不同周次交替), 都列出来并标注周次.
实验课单独标色, 标注 "第N周".

"""

from __future__ import annotations

import re

from camp import settings
from camp.data import semester

WEEKDAYS = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]

# 不再出现的课 (与 jwxt.timetable.EXCLUDED 保持一致, 名单在 config/app.json 的 exclude_courses)
EXCLUDED = tuple(settings.excluded_courses())
GROUPS = [(1, 2), (3, 4), (5, 6), (7, 8), (9, 10), (11, 12)]
PERIOD_TIME = semester.periods()

# 节次分组标签的上课时间来自 config/semester.json 的 periods
GROUP_LABELS = {
    (first, last): f"{first}-{last} 节\n{PERIOD_TIME.get(first, ('', ''))[0]}"
    for first, last in GROUPS
}
START_TO_PERIOD = {value[0]: key for key, value in PERIOD_TIME.items()}


def _time_span(first: int, last: int) -> tuple[str, str]:
    start = PERIOD_TIME.get(first, ("", ""))[0]
    end = PERIOD_TIME.get(last, ("", ""))[1]
    return start, end


def _first_period(text: str) -> int | None:
    nums = [int(x) for x in re.findall(r"\d+", text or "")]
    return min(nums) if nums else None


def _group_of(period: int) -> tuple[int, int]:
    if period <= 2:
        return (1, 2)
    if period <= 4:
        return (3, 4)
    if period <= 6:
        return (5, 6)
    if period <= 8:
        return (7, 8)
    if period <= 10:
        return (9, 10)
    return (11, 12)


def week_of(zcd: str) -> tuple[int, int] | None:
    """解析 '1-10周' -> (1, 10)."""
    match = re.search(r"(\d+)\s*-\s*(\d+)\s*周", zcd or "")
    if match:
        return int(match.group(1)), int(match.group(2))
    single = re.search(r"(\d+)\s*周", zcd or "")
    if single:
        n = int(single.group(1))
        return n, n
    return None


def in_week(zcd: str, week: int) -> bool:
    span = week_of(zcd)
    return bool(span and span[0] <= week <= span[1])


def filter_week(theory: list[dict], labs: list[dict], week: int) -> tuple[list[dict], list[dict]]:
    """只保留指定周次会上到的课."""
    keep_theory = [r for r in theory if in_week(r.get("zcd") or "", week)]
    keep_labs = [r for r in labs if r.get("week") == week]
    return keep_theory, keep_labs


def build(
    theory: list[dict],
    labs: list[dict],
    extras: list[dict] | None = None,
) -> dict[tuple[int, int, int], list[dict]]:
    """返回 {(weekday, g1, g2): [条目]}."""
    grid: dict[tuple[int, int, int], list[dict]] = {}

    def add(weekday: int, period: int, item: dict) -> None:
        g1, g2 = _group_of(period)
        grid.setdefault((weekday, g1, g2), []).append(item)

    for row in theory:
        name = row.get("kcmc") or ""
        if any(key in name for key in EXCLUDED):
            continue
        day = WEEKDAYS.index(row.get("xqjmc") or "") + 1 if row.get("xqjmc") in WEEKDAYS else 0
        nums = [int(x) for x in re.findall(r"\d+", row.get("jcs") or "")]
        if not day or not nums:
            continue
        period = min(nums)
        last = max(nums)
        start, end = _time_span(period, last)
        add(
            day,
            period,
            {
                "kind": "theory",
                "name": name,
                "weeks": row.get("zcd") or "",
                "place": row.get("cdmc") or "",
                "teacher": row.get("xm") or "",
                "periods": row.get("jcs") or "",
                "start": start,
                "end": end,
            },
        )

    for row in labs:
        if not row.get("weekday") or not row.get("start"):
            continue
        start, end = _time_span(row["start"], row["end"])
        add(
            row["weekday"],
            row["start"],
            {
                "kind": "lab",
                "name": row.get("project") or row.get("course") or "",
                "weeks": f"第{row.get('week')}周",
                "place": row.get("place") or "",
                "teacher": row.get("teacher") or "",
                "periods": f"{row.get('start')}-{row.get('end')}节",
                "course": row.get("course") or "",
                "start": start,
                "end": end,
            },
        )

    for row in extras or []:
        weekday = int(row.get("weekday") or 0)
        period = START_TO_PERIOD.get(row.get("start") or "")
        if not weekday or not period:
            continue
        add(
            weekday,
            period,
            {
                "kind": "event",
                "name": row.get("title") or "",
                "weeks": row.get("weeks") or "",
                "place": row.get("place") or "",
                "teacher": row.get("teacher") or "",
                "time": row.get("time") or "",
                "start": row.get("start") or "",
                "end": row.get("end") or "",
            },
        )

    return grid


def render_markdown_vertical(
    theory: list[dict],
    labs: list[dict],
    title: str = "课表",
    extras: list[dict] | None = None,
    pending: list[str] | None = None,
    dates: list[str] | None = None,
) -> str:
    grid = build(theory, labs, extras)
    lines = [f"# {title}", ""]
    for day in range(1, 8):
        items = []
        for (d, _g1, _g2), group in grid.items():
            if d == day:
                items.extend(group)
        items.sort(key=lambda x: (x.get("start") or "99:99", x["name"]))
        label = WEEKDAYS[day - 1]
        if dates:
            label += f"  {dates[day - 1]}"
        lines.append(f"## {label}")
        if not items:
            lines.append("")
            lines.append("无课")
            lines.append("")
            continue
        for item in items:
            clock = f'{item["start"]}-{item["end"]}' if item.get("start") else ""
            if item["kind"] == "lab":
                meta = " · ".join(
                    x for x in (item.get("course"), item["weeks"], item.get("teacher")) if x
                )
            elif item["kind"] == "event":
                parts = []
                if not item.get("start") and item.get("time"):
                    parts.append(item["time"])
                if item.get("teacher"):
                    parts.append(item["teacher"])
                meta = " · ".join(parts)
            else:
                meta = " · ".join(x for x in (item["weeks"], item.get("teacher")) if x)
            place = item.get("place") or ""
            lines.append(
                f"- `{clock}` **{item['name']}**"
                + (f"  {place}" if place else "")
                + (f"  ·  {meta}" if meta else "")
            )
        lines.append("")
    if pending:
        lines.append("时间待定: " + " · ".join(pending))
    return "\n".join(lines).rstrip() + "\n"


def render_markdown(
    theory: list[dict],
    labs: list[dict],
    title: str = "课表",
    extras: list[dict] | None = None,
    pending: list[str] | None = None,
) -> str:
    grid = build(theory, labs, extras)
    lines = [f"# {title}", ""]
    header = "| 节次 | " + " | ".join(d.replace("星期", "周") for d in WEEKDAYS) + " |"
    lines.append(header)
    lines.append("|" + "---|" * 8)
    for g1, g2 in GROUPS:
        cells = []
        for day in range(1, 8):
            items = grid.get((day, g1, g2), [])
            if not items:
                cells.append("")
                continue
            cells.append(
                "<br>".join(
                    (
                        f"**{i['name']}** {i.get('course', '')} {i['weeks']}"
                        if i["kind"] == "lab"
                        else f"**{i['name']}** {i['weeks']}"
                    )
                    for i in items
                )
            )
        label = GROUP_LABELS[(g1, g2)].replace("\n", " ")
        lines.append(f"| {label} | " + " | ".join(cells) + " |")
    lines += ["", "实验课在格子里标了第几周, 其余为理论课周次."]
    if pending:
        lines.append("")
        lines.append("时间待定: " + " · ".join(pending))
    return "\n".join(lines) + "\n"
