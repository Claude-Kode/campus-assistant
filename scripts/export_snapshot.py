"""把三个数据源合成一份结构化快照.

    教务系统课表  ->  lessons
    教务系统考试  ->  exams
    实践教学实验课 ->  labs

用法:
    uv run python scripts/export_snapshot.py
"""

from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path

import httpx

from campus.adapters.sjjx import session as sjjx

ROOT = Path(__file__).resolve().parent.parent
AUTH_JWXT = ROOT / ".auth" / "jwxt" / "session.json"
OUT = ROOT / "data" / "out"

JWXT = "https://jwxt.swust.edu.cn"
XSKB = "/jw/controller/common/sykbsj/getXskbByParam"
KWGL = "/kwgl/kscx_cxXsksxxIndex.html"
DQZC = "/jw/controller/common/sykbsj/getDqzc"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


def strip_tags(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", text).strip()


def jwxt_client() -> httpx.Client:
    client = httpx.Client(
        base_url=JWXT,
        follow_redirects=True,
        timeout=30.0,
        headers={"User-Agent": UA, "X-Requested-With": "XMLHttpRequest"},
    )
    for item in json.loads(AUTH_JWXT.read_text(encoding="utf-8")):
        if item.get("value"):
            client.cookies.set(
                item["name"], item["value"],
                domain=item.get("domain") or "", path=item.get("path") or "/",
            )
    return client


def fetch_lessons(client: httpx.Client, xnm: str, xqm: str) -> list[dict]:
    resp = client.post(XSKB, json={"jsdm": "xs", "xnm": xnm, "xqm": xqm, "kbzl": "xq"})
    data = resp.json()
    lessons = []
    for item in (data.get("data") or {}).get("kbList") or []:
        lessons.append(
            {
                "course": item.get("kcmc"),
                "course_code": item.get("kch"),
                "weekday": item.get("xqjmc"),
                "periods": item.get("jcs"),
                "weeks": item.get("zcd"),
                "location": item.get("cdmc"),
                "teacher": item.get("xm"),
                "credit": item.get("xf"),
            }
        )
    return lessons


def fetch_exams(client: httpx.Client, xnm: str, xqm: str) -> list[dict]:
    payload = {
        "xnm": xnm, "xqm": xqm, "ksmcdmb_id": "", "kch": "", "kc": "", "id": "",
        "_search": "false", "nd": "1796116500000",
        "queryModel.showCount": "100", "queryModel.currentPage": "1",
        "queryModel.sortName": "", "queryModel.sortOrder": "asc",
    }
    resp = client.post(KWGL, params={"doType": "query", "gnmkdm": "N358105"}, data=payload)
    data = resp.json()
    exams = []
    for item in data.get("items") or []:
        exams.append(
            {
                "course": item.get("kcmc"),
                "name": item.get("ksmc"),
                "time": item.get("kssj"),
                "location": item.get("cdmc"),
                "credit": item.get("xf"),
            }
        )
    return exams


def parse_labs(html: str) -> list[dict]:
    for table in re.findall(r"<table\b[\s\S]*?</table>", html, re.I):
        if "项目名称" not in table:
            continue
        rows = re.findall(r"<tr\b[\s\S]*?</tr>", table, re.I)
        if not rows:
            continue
        header = [strip_tags(c) for c in re.findall(r"<t[hd][^>]*>([\s\S]*?)</t[hd]>", rows[0], re.I)]
        labs = []
        for row in rows[1:]:
            cells = [strip_tags(c) for c in re.findall(r"<t[hd][^>]*>([\s\S]*?)</t[hd]>", row, re.I)]
            if cells and any(cells):
                labs.append(dict(zip(header, cells)))
        return labs
    return []


def fetch_labs() -> list[dict]:
    client = sjjx.load_client()
    if client is None:
        return []
    base = "https://sjjx.dean.swust.edu.cn/teachn/teachnAction/index.action"
    labs: list[dict] = []
    seen: set[str] = set()
    empty_pages = 0
    # 服务端分页有 bug: pageNum=1 和 0 返回同一页, 所以不能用"遇到重复就停"
    for page in range(0, 12):
        params = {
            "page.pageNum": str(page),
            "currTeachCourseCode": "",
            "currWeek": "",
            "currYearterm": "2026-2027-1",
        }
        resp = client.get(base, params=params)
        rows = parse_labs(resp.text)
        fresh = [row for row in rows if json.dumps(row, ensure_ascii=False) not in seen]
        if not fresh:
            empty_pages += 1
            if empty_pages >= 2:
                break
            continue
        empty_pages = 0
        for row in fresh:
            seen.add(json.dumps(row, ensure_ascii=False))
        labs.extend(fresh)
    return labs


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)

    jwxt = jwxt_client()
    current_week = (jwxt.get(DQZC).json().get("data") or {}).get("dqzc")

    lessons = fetch_lessons(jwxt, "2026", "3")
    exams = fetch_exams(jwxt, "2026", "3")
    labs = fetch_labs()

    snapshot = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "semester": "2026-2027-1",
        "current_week": current_week,
        "counts": {"lessons": len(lessons), "exams": len(exams), "labs": len(labs)},
        "lessons": lessons,
        "exams": exams,
        "labs": labs,
    }

    path = OUT / f"snapshot-{datetime.now():%Y%m%d-%H%M%S}.json"
    path.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")

    print(f"当前教学周: {current_week}")
    print(f"课表 {len(lessons)} 条 / 考试 {len(exams)} 条 / 实验项目 {len(labs)} 条")
    print(f"输出: {path}")
    if labs:
        print("\n实验项目样例:")
        for lab in labs[:3]:
            print("  " + " | ".join(f"{k}={v}" for k, v in list(lab.items())[:6]))
    jwxt.close()


if __name__ == "__main__":
    main()
