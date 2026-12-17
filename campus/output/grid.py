"""学期课表: 教务理论课 + 实践教学实验课, 合并成一张周表.

网格按节次分组 (1-2 / 3-4 / 5-6 / 7-8 / 9-10 / 11-12), 列是周一到周日.
同一个格子里可以有多门课 (不同周次交替), 都列出来并标注周次.
实验课单独标色, 标注 "第N周".

竖版模板: assets/templates/kb-template.png (与 assets/templates/kb-template.html 同源, 由 scripts/make_template.py 生成).
左侧时间, 中间课程名/实验项目, 右侧地点, 下方教师小字.
"""

from __future__ import annotations

import re

from campus import settings
from campus.data import semester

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


def _cell(items: list[dict]) -> str:
    if not items:
        return ""
    parts = []
    for item in items:
        if item["kind"] == "lab":
            meta = " · ".join(
                x for x in (item.get("course"), item["weeks"], item["place"]) if x
            )
        elif item["kind"] == "event":
            meta = " · ".join(
                x for x in (item.get("time"), item.get("place")) if x
            )
        else:
            meta = " · ".join(x for x in (item["weeks"], item["place"]) if x)
        parts.append(
            f'<div class="item {item["kind"]}">'
            f'<div class="n">{item["name"]}</div>'
            + (f'<div class="m">{meta}</div>' if meta else "")
            + (f'<div class="t">{item["teacher"]}</div>' if item.get("teacher") else "")
            + "</div>"
        )
    return "".join(parts)


def render_html(
    theory: list[dict],
    labs: list[dict],
    title: str = "课表",
    extras: list[dict] | None = None,
    pending: list[str] | None = None,
) -> str:
    grid = build(theory, labs, extras)
    head = "".join(f"<th>{d.replace('星期', '周')}</th>" for d in WEEKDAYS)
    pending_html = ""
    if pending:
        pending_html = f'<div class="pending">时间待定：{" · ".join(pending)}</div>'
    body = []
    for g1, g2 in GROUPS:
        cells = []
        for day in range(1, 8):
            items = grid.get((day, g1, g2), [])
            cells.append(f"<td>{_cell(items)}</td>")
        label = GROUP_LABELS[(g1, g2)].replace("\n", "<br>")
        body.append(f'<tr><th class="p">{label}</th>{"".join(cells)}</tr>')

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 30px; background: #f2f3f5;
         font-family: "Microsoft YaHei", "Segoe UI", system-ui; color: #1f2329; }}
  .card {{ max-width: 1240px; margin: 0 auto; background: #fff; border-radius: 18px;
           padding: 30px 32px 24px; box-shadow: 0 10px 30px rgba(0,0,0,.06); }}
  h1 {{ font-size: 22px; margin: 0 0 6px; }}
  .sub {{ color: #8a919c; font-size: 12px; margin-bottom: 18px; }}
  table {{ width: 100%; border-collapse: separate; border-spacing: 5px; }}
  th {{ font-size: 12px; color: #5b6472; font-weight: 600; padding: 6px 4px; }}
  th.p {{ width: 78px; text-align: left; padding-left: 8px; font-size: 11px; line-height: 1.5; }}
  td {{ width: 13.4%; vertical-align: top; background: #fafbfc; border-radius: 10px;
        padding: 6px; min-height: 54px; }}
  .item {{ border-radius: 8px; padding: 6px 7px; margin-bottom: 4px; }}
  .item.theory {{ background: #eef4ff; border-left: 3px solid #4a7dff; }}
  .item.lab {{ background: #fff4e6; border-left: 3px solid #f08c00; }}
  .item.event {{ background: #f1f3f5; border-left: 3px solid #868e96; }}
  .n {{ font-size: 12px; font-weight: 700; line-height: 1.35; }}
  .m {{ font-size: 10px; color: #67707d; margin-top: 2px; line-height: 1.4; }}
  .t {{ font-size: 10px; color: #8a919c; margin-top: 1px; }}
  .legend {{ margin-top: 14px; font-size: 11px; color: #8a919c; }}
  .pending {{ margin-top: 12px; font-size: 12px; color: #b35c00; background: #fff7ed;
              border-radius: 8px; padding: 8px 12px; display: inline-block; }}
  .dot {{ display: inline-block; width: 9px; height: 9px; border-radius: 3px; margin: 0 4px 0 12px; }}
</style></head>
<body><div class="card">
  <h1>{title}</h1>
  <div class="sub">理论课来自教务系统 · 实验课来自实践教学系统</div>
  <table>
    <tr><th></th>{head}</tr>
    {"".join(body)}
  </table>
  <div class="legend">
    <span class="dot" style="background:#4a7dff"></span>理论课
    <span class="dot" style="background:#f08c00"></span>实验课
    <span class="dot" style="background:#868e96"></span>临时安排
  </div>
  {pending_html}
</div></body></html>"""


def _vertical_rows(items: list[dict]) -> str:
    if not items:
        return '<div class="empty">无课</div>'
    rows = []
    for item in items:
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
            meta = " · ".join(
                x for x in (item["weeks"], item.get("teacher")) if x
            )
        clock = ""
        if item.get("start") and item.get("end"):
            clock = f'{item["start"]}-{item["end"]}'
        place = item.get("place") or ""
        rows.append(
            f'<div class="row {item["kind"]}">'
            f'<div class="clock">{clock}</div>'
            f'<div class="body">'
            f'<div class="line"><span class="name">{item["name"]}</span>'
            + (f'<span class="place">{place}</span>' if place else "")
            + "</div>"
            + (f'<div class="meta">{meta}</div>' if meta else "")
            + "</div></div>"
        )
    return "".join(rows)


def render_html_vertical(
    theory: list[dict],
    labs: list[dict],
    title: str = "课表",
    extras: list[dict] | None = None,
    pending: list[str] | None = None,
    dates: list[str] | None = None,
) -> str:
    grid = build(theory, labs, extras)
    pending_html = ""
    if pending:
        pending_html = f'<div class="pending">时间待定：{" · ".join(pending)}</div>'

    sections = []
    for day in range(1, 8):
        items = []
        for (d, _g1, _g2), group in grid.items():
            if d == day:
                items.extend(group)
        items.sort(key=lambda x: (x.get("start") or "99:99", x["name"]))
        label = WEEKDAYS[day - 1]
        if dates:
            label += f"  {dates[day - 1]}"
        sections.append(
            f'<section class="day"><div class="day-head">{label}</div>'
            f"{_vertical_rows(items)}</section>"
        )

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 30px; background: #f2f3f5;
         font-family: "Microsoft YaHei", "Segoe UI", system-ui; color: #1f2329; }}
  .card {{ max-width: 760px; margin: 0 auto; background: #fff; border-radius: 18px;
           padding: 30px 34px 24px; box-shadow: 0 10px 30px rgba(0,0,0,.06); }}
  h1 {{ font-size: 21px; margin: 0 0 6px; }}
  .sub {{ color: #8a919c; font-size: 12px; margin-bottom: 18px; }}
  .day {{ margin-bottom: 14px; }}
  .day-head {{ font-size: 13px; font-weight: 700; color: #5b6472; padding: 6px 0 5px;
               border-bottom: 1px solid #eef0f3; }}
  .row {{ display: flex; gap: 12px; padding: 8px 10px; margin-top: 6px; border-radius: 8px; }}
  .row.theory {{ background: #eef4ff; border-left: 3px solid #4a7dff; }}
  .row.lab {{ background: #fff4e6; border-left: 3px solid #f08c00; }}
  .row.event {{ background: #f1f3f5; border-left: 3px solid #868e96; }}
  .clock {{ width: 104px; flex: 0 0 104px; font-size: 11px; color: #67707d; padding-top: 3px; }}
  .body {{ flex: 1; min-width: 0; }}
  .line {{ display: flex; align-items: baseline; justify-content: space-between; gap: 14px; }}
  .name {{ font-size: 13px; font-weight: 700; line-height: 1.4; }}
  .place {{ font-size: 13px; font-weight: 600; color: #4b5563; text-align: right;
            white-space: nowrap; }}
  .meta {{ font-size: 11px; color: #8a919c; margin-top: 2px; line-height: 1.45; }}
  .empty {{ font-size: 12px; color: #b3b9c2; padding: 6px 10px; }}
  .legend {{ margin-top: 12px; font-size: 11px; color: #8a919c; }}
  .dot {{ display: inline-block; width: 9px; height: 9px; border-radius: 3px; margin: 0 4px 0 12px; }}
  .pending {{ margin-top: 12px; font-size: 12px; color: #b35c00; background: #fff7ed;
              border-radius: 8px; padding: 8px 12px; }}
</style></head>
<body><div class="card">
  <h1>{title}</h1>
  <div class="sub">理论课来自教务系统 · 实验课来自实践教学系统</div>
  {"".join(sections)}
  <div class="legend">
    <span class="dot" style="background:#4a7dff"></span>理论课
    <span class="dot" style="background:#f08c00"></span>实验课
    <span class="dot" style="background:#868e96"></span>临时安排
  </div>
  {pending_html}
</div></body></html>"""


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
