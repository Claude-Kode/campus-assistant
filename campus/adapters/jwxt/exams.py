"""教务系统考试查询."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import httpx

from campus import settings
from campus.config import AUTH_DIR, DATA_DIR

JWXT = settings.url("jwxt")
KWGL = "/kwgl/kscx_cxXsksxxIndex.html"
DQZC = "/jw/controller/common/sykbsj/getDqzc"
OUT = DATA_DIR / "out"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)

TIME_RE = re.compile(r"\((\d{4}-\d{2}-\d{2})\)\s*(\d{2}:\d{2})-(\d{2}:\d{2})")


def _client() -> httpx.Client:
    client = httpx.Client(
        base_url=JWXT,
        follow_redirects=True,
        timeout=30.0,
        headers={
            "User-Agent": UA,
            "X-Requested-With": "XMLHttpRequest",
            "Referer": f"{JWXT}/jw-base/",
        },
    )
    path = AUTH_DIR / "jwxt" / "session.json"
    for item in json.loads(path.read_text(encoding="utf-8")):
        if item.get("value"):
            client.cookies.set(
                item["name"], item["value"],
                domain=item.get("domain") or "", path=item.get("path") or "/",
            )
    return client


def fetch_exams() -> tuple[str, list[dict]]:
    with _client() as client:
        week_resp = client.get(DQZC)
        week = (week_resp.json().get("data") or {}).get("dqzc") if week_resp.status_code == 200 else None

        params = settings.jwxt_params()
        payload = {
            "xnm": str(params.get("xnm") or ""), "xqm": str(params.get("xqm") or ""),
            "ksmcdmb_id": "", "kch": "", "kc": "", "id": "",
            "_search": "false", "nd": str(int(datetime.now().timestamp() * 1000)),
            "queryModel.showCount": "100", "queryModel.currentPage": "1",
            "queryModel.sortName": "", "queryModel.sortOrder": "asc",
        }
        resp = client.post(KWGL, params={"doType": "query", "gnmkdm": "N358105"}, data=payload)
        resp.raise_for_status()
        items = resp.json().get("items") or []

    exams = []
    for item in items:
        raw = item.get("kssj") or ""
        match = TIME_RE.search(raw)
        exams.append(
            {
                "course": item.get("kcmc"),
                "exam_name": item.get("ksmc"),
                "time": raw,
                "date": match.group(1) if match else None,
                "start": match.group(2) if match else None,
                "end": match.group(3) if match else None,
                "location": item.get("cdmc"),
                "campus": item.get("cdxqmc"),
                "seat": item.get("zwh"),
                "credit": item.get("xf"),
                "teacher": (item.get("jsxx") or "").split("/")[-1] or None,
            }
        )
    exams.sort(key=lambda e: (e["date"] or "9999-99-99", e["start"] or "99:99"))
    return week or "?", exams


def upcoming(exams: list[dict]) -> list[dict]:
    today = datetime.now().date()
    result = []
    for exam in exams:
        if not exam["date"]:
            result.append(exam)
            continue
        if datetime.strptime(exam["date"], "%Y-%m-%d").date() >= today:
            result.append(exam)
    return result


def format_compact(week: str, exams: list[dict], show_past: bool = False) -> str:
    rows = [f"第 {week} 周 | 考试 {len(exams)} 场"]
    for exam in (exams if show_past else upcoming(exams)):
        if not exam["date"]:
            rows.append(f"待定          {exam['course']}  (学院未发布)")
            continue
        rows.append(
            f"{exam['date'][5:]} {exam['start']}  {exam['course']}  "
            f"{exam['location']}  座位{exam['seat']}"
        )
    return "\n".join(rows)


def render_markdown(week: str, exams: list[dict], fetched_at: str) -> str:
    now = datetime.now()
    lines = [
        "# 期末考试安排",
        "",
        f"> 教务系统 · 数据时间 {fetched_at} · 当前第 {week} 周",
        "",
        "| 日期 | 时间 | 课程 | 地点 | 座位 | 学分 | 教师 |",
        "|---|---|---|---|---|---|---|",
    ]
    past = []
    for exam in exams:
        if not exam["date"]:
            lines.append(
                f"| 待定 | 待定 | {exam['course']} | 待定 | 待定 | {exam['credit']} | {exam['teacher'] or ''} |"
            )
            continue
        day = datetime.strptime(exam["date"], "%Y-%m-%d")
        delta = (day.date() - now.date()).days
        if delta < 0:
            past.append(exam)
            continue
        tag = "今天" if delta == 0 else ("明天" if delta == 1 else f"{delta} 天后")
        lines.append(
            f"| {exam['date']} ({tag}) | {exam['start']}-{exam['end']} | {exam['course']} | "
            f"{exam['location']} | {exam['seat']} | {exam['credit']} | {exam['teacher'] or ''} |"
        )
    if past:
        lines += ["", "## 已结束", ""]
        for exam in past:
            lines.append(f"- {exam['course']}: {exam['date']} {exam['start']}, {exam['location']}")
    lines += ["", "## 说明", "", "- 座位号来自教务系统 `zwh` 字段."]
    return "\n".join(lines)


def write(week: str, exams: list[dict]) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    fetched_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    (OUT / "exams-latest.json").write_text(
        json.dumps({"fetched_at": fetched_at, "current_week": week, "exams": exams},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    path = OUT / "exams-latest.md"
    path.write_text(render_markdown(week, exams, fetched_at), encoding="utf-8")
    return path


def export() -> Path:
    week, exams = fetch_exams()
    return write(week, exams)


CAL_SOURCE = "jwxt-exam"


def calendar_events(items: list[dict]) -> list[dict]:
    """考试转成日程事件. 过去的考试不写."""
    today = datetime.now().date().isoformat()
    events = []
    for exam in items:
        day = exam.get("date")
        if not day or day < today:
            continue
        events.append(
            {
                "title": f"考试 {exam['course']}",
                "kind": "exam",
                "date": day,
                "start": exam.get("start"),
                "end": exam.get("end"),
                "place": exam.get("location") or "",
                "extra": f"座位 {exam['seat']}" if exam.get("seat") else "",
                "source": CAL_SOURCE,
            }
        )
    return events


def import_into_calendar(use_live: bool = True) -> tuple[int, int, str]:
    """把未来考试写进日程表, 覆盖上次导入的考试.

    优先实时查询, 失败退回 data/out/exams-latest.json.
    """
    from campus.data import agenda

    items: list[dict] | None = None
    source = "live"
    if use_live:
        try:
            _, items = fetch_exams()
        except Exception:
            items = None
    if items is None:
        source = "cache"
        path = OUT / "exams-latest.json"
        if not path.exists():
            return 0, 0, "none"
        items = json.loads(path.read_text(encoding="utf-8")).get("exams") or []

    data = agenda.load()
    before = len([e for e in data["events"] if e.get("source") == CAL_SOURCE])
    data["events"] = [e for e in data["events"] if e.get("source") != CAL_SOURCE]

    added = 0
    for event in calendar_events(items):
        agenda.add_event(data, **event)
        added += 1

    agenda.save(data)
    return added, before, source


def render_exam_html(week: str, exams: list[dict], fetched_at: str) -> str:
    """考试表导出成图片用的 HTML."""
    today = datetime.now().date()
    upcoming: list[dict] = []
    past: list[dict] = []
    for exam in exams:
        if not exam.get("date"):
            upcoming.append(exam)
            continue
        day = datetime.strptime(exam["date"], "%Y-%m-%d").date()
        (past if day < today else upcoming).append(exam)

    weeks = "一二三四五六日"

    def row(exam: dict, muted: bool = False) -> str:
        if not exam.get("date"):
            date_cell = '<span class="d">待定</span>'
            time_cell = "-"
        else:
            day = datetime.strptime(exam["date"], "%Y-%m-%d")
            date_cell = (
                f'<span class="d">{day.strftime("%Y-%m-%d")}</span>'
                f'<span class="w">周{weeks[day.weekday()]}</span>'
            )
            time_cell = f"{exam.get('start') or ''}-{exam.get('end') or ''}"
        cls = "muted" if muted else ""
        return (
            f'<tr class="{cls}">'
            f"<td class='date'>{date_cell}</td>"
            f"<td class='time'>{time_cell}</td>"
            f"<td class='course'>{exam.get('course') or ''}</td>"
            f"<td>{exam.get('location') or '-'}</td>"
            f"<td class='seat'>{exam.get('seat') or '-'}</td>"
            f"<td class='teacher'>{exam.get('teacher') or ''}</td>"
            "</tr>"
        )

    body = "".join(row(e) for e in upcoming)
    if not upcoming:
        body = '<tr><td colspan="6" class="empty">暂无未开始的考试</td></tr>'

    past_html = ""
    if past:
        items = "".join(
            f"<span>{e.get('course')} {str(e.get('date'))[5:]} {e.get('start') or ''}</span>"
            for e in past
        )
        past_html = f'<div class="past"><b>已结束</b>{items}</div>'

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 36px; background: #f2f3f5;
         font-family: "Microsoft YaHei", "Segoe UI", system-ui; color: #1f2329; }}
  .card {{ width: 1080px; margin: 0 auto; background: #fff; border-radius: 18px;
           padding: 32px 36px 26px; box-shadow: 0 10px 30px rgba(0,0,0,.06); }}
  header {{ display: flex; align-items: baseline; gap: 14px; padding-bottom: 16px;
            border-bottom: 1px solid #eceef1; }}
  h1 {{ margin: 0; font-size: 26px; letter-spacing: .5px; }}
  .sub {{ color: #8a8f99; font-size: 13px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 6px; }}
  th {{ text-align: left; font-size: 12px; color: #9aa0a8; font-weight: 600;
        padding: 14px 10px 8px; border-bottom: 1px solid #eceef1; }}
  td {{ padding: 14px 10px; font-size: 15px; border-bottom: 1px dashed #eff1f4; }}
  tr:last-child td {{ border-bottom: 0; }}
  .date {{ width: 150px; }}
  .date .d {{ font-weight: 700; font-variant-numeric: tabular-nums; display: block; }}
  .date .w {{ color: #8a8f99; font-size: 12px; }}
  .time {{ width: 130px; color: #604FFD; font-variant-numeric: tabular-nums; }}
  .course {{ font-weight: 600; }}
  .seat {{ width: 70px; font-weight: 700; color: #604FFD; }}
  .teacher {{ width: 100px; color: #6b7280; }}
  tr.muted td {{ color: #b6bbc2; }}
  .empty {{ text-align: center; color: #b6bbc2; padding: 30px; }}
  .past {{ margin-top: 14px; padding-top: 14px; border-top: 1px solid #eceef1;
           color: #9aa0a8; font-size: 12.5px; }}
  .past b {{ color: #6b7280; margin-right: 10px; }}
  .past span {{ margin-right: 16px; }}
</style></head><body>
<div class="card">
  <header><h1>期末考试安排</h1>
    <span class="sub">第 {week} 周 · 抓取于 {fetched_at}</span></header>
  <table>
    <thead><tr>
      <th>日期</th><th>时间</th><th>课程</th><th>地点</th><th>座位</th><th>教师</th>
    </tr></thead>
    <tbody>{body}</tbody>
  </table>
  {past_html}
</div>
</body></html>"""
