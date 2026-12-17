"""查询教务系统考试安排, 输出 JSON + Markdown.

用法:
    uv run python scripts/export_exams.py
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
AUTH = ROOT / ".auth" / "jwxt" / "session.json"
OUT = ROOT / "data" / "out"

JWXT = "https://jwxt.swust.edu.cn"
KWGL = "/kwgl/kscx_cxXsksxxIndex.html"
DQZC = "/jw/controller/common/sykbsj/getDqzc"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)

TIME_RE = re.compile(r"\((\d{4}-\d{2}-\d{2})\)\s*(\d{2}:\d{2})-(\d{2}:\d{2})")


def client() -> httpx.Client:
    c = httpx.Client(
        base_url=JWXT,
        follow_redirects=True,
        timeout=30.0,
        headers={
            "User-Agent": UA,
            "X-Requested-With": "XMLHttpRequest",
            "Referer": f"{JWXT}/jw-base/",
        },
    )
    for item in json.loads(AUTH.read_text(encoding="utf-8")):
        if item.get("value"):
            c.cookies.set(
                item["name"], item["value"],
                domain=item.get("domain") or "", path=item.get("path") or "/",
            )
    return c


def fetch() -> tuple[str, list[dict]]:
    with client() as c:
        week = (c.get(DQZC).json().get("data") or {}).get("dqzc")
        payload = {
            "xnm": "2026", "xqm": "3", "ksmcdmb_id": "", "kch": "", "kc": "", "id": "",
            "_search": "false", "nd": str(int(datetime.now().timestamp() * 1000)),
            "queryModel.showCount": "100", "queryModel.currentPage": "1",
            "queryModel.sortName": "", "queryModel.sortOrder": "asc",
        }
        resp = c.post(KWGL, params={"doType": "query", "gnmkdm": "N358105"}, data=payload)
        resp.raise_for_status()
        items = resp.json().get("items") or []

    exams = []
    for it in items:
        raw_time = it.get("kssj") or ""
        m = TIME_RE.search(raw_time)
        exams.append(
            {
                "course": it.get("kcmc"),
                "course_code": it.get("kch"),
                "exam_name": it.get("ksmc"),
                "time": raw_time,
                "date": m.group(1) if m else None,
                "start": m.group(2) if m else None,
                "end": m.group(3) if m else None,
                "location": it.get("cdmc"),
                "campus": it.get("cdxqmc"),
                "seat": it.get("zwh"),
                "credit": it.get("xf"),
                "teacher": (it.get("jsxx") or "").split("/")[-1] or None,
                "format": it.get("khfs"),
            }
        )
    exams.sort(key=lambda e: (e["date"] or "9999-99-99", e["start"] or "99:99"))
    return week, exams


def render(week: str, exams: list[dict], fetched_at: str) -> str:
    now = datetime.now()
    lines = [
        "# 期末考试安排",
        "",
        f"> 教务系统实时查询 · 抓取时间 {fetched_at} · 当前第 {week} 周",
        "",
        "| 日期 | 时间 | 课程 | 地点 | 座位 | 学分 | 教师 |",
        "|---|---|---|---|---|---|---|",
    ]
    past = []
    for e in exams:
        if not e["date"]:
            lines.append(
                f"| 待定 | 待定 | {e['course']} | 待定 | 待定 | {e['credit']} | {e['teacher'] or ''} |"
            )
            continue
        d = datetime.strptime(e["date"], "%Y-%m-%d")
        days = (d.date() - now.date()).days
        if days < 0:
            past.append(e)
            continue
        tag = "今天" if days == 0 else ("明天" if days == 1 else f"{days} 天后")
        lines.append(
            f"| {e['date']} ({tag}) | {e['start']}-{e['end']} | {e['course']} | "
            f"{e['location']} | {e['seat']} | {e['credit']} | {e['teacher'] or ''} |"
        )
    if past:
        lines += ["", "## 已结束", ""]
        for e in past:
            lines.append(
                f"- {e['course']}: {e['date']} {e['start']}, {e['location']}, 座位 {e['seat']}"
            )
    lines += [
        "",
        "## 说明",
        "",
        "- 座位号来自教务系统 `zwh` 字段.",
        "- 大学物理B2 显示 `未放开不可查`, 表示学院还没发布考场.",
    ]
    return "\n".join(lines)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    week, exams = fetch()
    fetched_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")

    (OUT / "exams-latest.json").write_text(
        json.dumps({"fetched_at": fetched_at, "current_week": week, "exams": exams},
                   ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    md = render(week, exams, fetched_at)
    (OUT / "exams-latest.md").write_text(md, encoding="utf-8")
    print(md)
    print(f"\n输出: {OUT / 'exams-latest.md'}")


if __name__ == "__main__":
    main()
