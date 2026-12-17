"""本学期课程总表.

数据来自课表接口的 kbList, 按课程号聚合:
    kcmc 课程名 / kch 课程号 / xf 学分 / xm 教师 / zcd 周次
    xqjmc 星期 / jcs 节次 / cdmc 地点 / kclb 类别
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

from campus.config import DATA_DIR
from campus.adapters.jwxt import timetable

OUT = DATA_DIR / "out" / "courses"
WEEKDAYS = {1: "周一", 2: "周二", 3: "周三", 4: "周四", 5: "周五", 6: "周六", 7: "周日"}


def _float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def build(items: list[dict]) -> dict:
    """按课程号聚合成课程列表."""
    table: dict[str, dict] = {}
    for item in items:
        code = (item.get("kch") or "").strip()
        name = (item.get("kcmc") or "").strip()
        if not code or not name:
            continue
        course = table.setdefault(
            code,
            {
                "code": code,
                "name": name,
                "credits": _float(item.get("xf")),
                "teachers": [],
                "weeks": [],
                "category": item.get("kclb") or "",
                "sessions": [],
            },
        )
        teacher = (item.get("xm") or "").strip()
        for name in re.split(r"[,，/]", teacher):
            name = name.strip()
            if name and name not in course["teachers"]:
                course["teachers"].append(name)
        zcd = (item.get("zcd") or "").strip()
        if zcd and zcd not in course["weeks"]:
            course["weeks"].append(zcd)
        weekday = timetable.WEEKDAYS.get((item.get("xqjmc") or "").strip())
        period = (item.get("jcs") or "").strip()
        place = timetable.CLEAN.sub("", item.get("cdmc") or "").strip()
        session = {"weekday": weekday, "period": period, "place": place}
        if weekday and session not in course["sessions"]:
            course["sessions"].append(session)

    courses = []
    for course in table.values():
        course["sessions"].sort(
            key=lambda s: (s["weekday"] or 9, int((s["period"] or "99").split("-")[0] or 99))
        )
        courses.append(course)
    courses.sort(
        key=lambda c: (
            c["sessions"][0]["weekday"] if c["sessions"] else 9,
            int((c["sessions"][0]["period"] or "99").split("-")[0] or 99) if c["sessions"] else 99,
            c["name"],
        )
    )
    total = sum(c["credits"] or 0 for c in courses)
    return {
        "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "count": len(courses),
        "total_credits": round(total, 2),
        "courses": courses,
    }


def fetch(use_live: bool = True) -> dict:
    items = None
    if use_live:
        try:
            items = timetable.fetch_kb()
        except Exception:
            items = None
    if not items:
        items = timetable.fetch_from_snapshot()
    if not items:
        raise RuntimeError("没有可用的课表数据")
    return build(items)


def _sessions_text(course: dict, sep: str = "; ") -> str:
    parts = []
    for session in course["sessions"]:
        weekday = WEEKDAYS.get(session["weekday"], "")
        period = session["period"]
        place = session["place"]
        text = f"{weekday} {period}节"
        if place:
            text += f" {place}"
        parts.append(text)
    return sep.join(parts)


def render_markdown(data: dict) -> str:
    lines = [
        "# 本学期课程总表",
        "",
        f"> 数据时间 {data['fetched_at']} · {data['count']} 门课 · "
        f"共 {data['total_credits']} 学分",
        "",
        "| 课程号 | 课程 | 学分 | 教师 | 周次 | 上课时间 | 类别 |",
        "|---|---|---|---|---|---|---|",
    ]
    for course in data["courses"]:
        credits = "" if course["credits"] is None else f"{course['credits']:g}"
        lines.append(
            f"| {course['code']} | {course['name']} | {credits} | "
            f"{'/'.join(course['teachers'])} | {'/'.join(course['weeks'])} | "
            f"{_sessions_text(course, '<br>')} | {course['category']} |"
        )
    return "\n".join(lines) + "\n"


def render_html(data: dict) -> str:
    rows = []
    for course in data["courses"]:
        credits = "" if course["credits"] is None else f"{course['credits']:g}"
        sessions = "".join(
            f'<div class="s">{WEEKDAYS.get(s["weekday"], "")} {s["period"]}节'
            + (f' <span class="place">{s["place"]}</span>' if s["place"] else "")
            + "</div>"
            for s in course["sessions"]
        )
        rows.append(
            "<tr>"
            f'<td class="code">{course["code"]}</td>'
            f'<td class="name">{course["name"]}</td>'
            f'<td class="credit">{credits}</td>'
            f'<td class="teacher">{"/".join(course["teachers"])}</td>'
            f'<td class="weeks">{"/".join(course["weeks"])}</td>'
            f'<td class="sessions">{sessions}</td>'
            f'<td class="cat">{course["category"]}</td>'
            "</tr>"
        )

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 36px; background: #f2f3f5;
         font-family: "Microsoft YaHei", "Segoe UI", system-ui; color: #1f2329; }}
  .card {{ width: 1180px; margin: 0 auto; background: #fff; border-radius: 18px;
           padding: 32px 34px 26px; box-shadow: 0 10px 30px rgba(0,0,0,.06); }}
  header {{ display: flex; align-items: baseline; gap: 14px; padding-bottom: 16px;
            border-bottom: 1px solid #eceef1; }}
  h1 {{ margin: 0; font-size: 26px; letter-spacing: .5px; }}
  .sub {{ color: #8a8f99; font-size: 13px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 4px; }}
  th {{ text-align: left; font-size: 12px; color: #9aa0a8; font-weight: 600;
        padding: 14px 8px 8px; border-bottom: 1px solid #eceef1; }}
  td {{ padding: 12px 8px; font-size: 13.5px; border-bottom: 1px dashed #eff1f4;
        vertical-align: top; }}
  tr:last-child td {{ border-bottom: 0; }}
  .code {{ color: #8a8f99; font-size: 12px; width: 92px; }}
  .name {{ font-weight: 600; font-size: 14.5px; width: 210px; }}
  .credit {{ width: 50px; font-weight: 700; color: #604FFD; }}
  .teacher {{ width: 110px; color: #4b5563; }}
  .weeks {{ width: 100px; color: #6b7280; }}
  .sessions .s {{ padding: 1px 0; color: #374151; }}
  .sessions .place {{ color: #9aa0a8; }}
  .cat {{ width: 92px; color: #9aa0a8; font-size: 12px; }}
</style></head><body>
<div class="card">
  <header><h1>本学期课程总表</h1>
    <span class="sub">{data['count']} 门课 · 共 {data['total_credits']} 学分 ·
    数据时间 {data['fetched_at']}</span></header>
  <table>
    <thead><tr>
      <th>课程号</th><th>课程</th><th>学分</th><th>教师</th>
      <th>周次</th><th>上课时间</th><th>类别</th>
    </tr></thead>
    <tbody>{''.join(rows)}</tbody>
  </table>
</div>
</body></html>"""


def write(data: dict) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "courses.json").write_text(
        json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    path = OUT / "courses.md"
    path.write_text(render_markdown(data), encoding="utf-8")
    return path


def format_compact(data: dict) -> str:
    rows = [f"课程 {data['count']} 门 | 共 {data['total_credits']} 学分"]
    for course in data["courses"]:
        credits = "" if course["credits"] is None else f"{course['credits']:g}"
        rows.append(
            f"{course['name'][:16]:<18}{credits:>5}  {'/'.join(course['weeks'])}  "
            f"{'/'.join(course['teachers'])}"
        )
    return "\n".join(rows)
