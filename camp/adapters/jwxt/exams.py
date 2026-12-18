"""教务系统考试查询."""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import httpx

from camp import settings
from camp.config import AUTH_DIR, DATA_DIR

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
                "camp": item.get("cdxqmc"),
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
    from camp.data import agenda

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
