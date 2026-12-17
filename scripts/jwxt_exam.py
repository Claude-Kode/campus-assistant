"""抓正方教务系统的考试安排.

用法:
    uv run python scripts/jwxt_exam.py
    uv run python scripts/jwxt_exam.py 2026 3
"""

from __future__ import annotations

import json
import re
import sys
from pathlib import Path

import httpx

AUTH = Path(__file__).resolve().parent.parent / ".auth" / "jwxt" / "session.json"
BASE = "https://jwxt.swust.edu.cn"
OUT = Path(__file__).resolve().parent.parent / "data" / "raw" / "swust-jwxt" / "live"
EXAM_PAGE = "/kwgl/kscx_cxXsksxxIndex.html"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)

FIELDS = [
    ("kcmc", "课程"),
    ("kssj", "考试时间"),
    ("cdmc", "地点"),
    ("ksmc", "考试名称"),
    ("ksfsmc", "考试方式"),
    ("xf", "学分"),
    ("jsxm", "教师"),
]


def client() -> httpx.Client:
    c = httpx.Client(
        base_url=BASE,
        follow_redirects=True,
        timeout=30.0,
        headers={
            "User-Agent": UA,
            "Accept": "application/json, text/javascript, */*; q=0.01",
            "X-Requested-With": "XMLHttpRequest",
        },
    )
    for item in json.loads(AUTH.read_text(encoding="utf-8")):
        if item.get("value"):
            c.cookies.set(
                item["name"], item["value"],
                domain=item.get("domain") or "", path=item.get("path") or "/",
            )
    return c


def main() -> None:
    xnm = sys.argv[1] if len(sys.argv) > 1 else "2026"
    xqm = sys.argv[2] if len(sys.argv) > 2 else "3"

    c = client()
    page = c.get(EXAM_PAGE, params={"gnmkdm": "N358105"})
    print(f"页面: {page.status_code}  {len(page.text)} 字符  {page.url}")
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "exam_index.html").write_text(page.text, encoding="utf-8")

    payload = {
        "xnm": xnm,
        "xqm": xqm,
        "ksmcdmb_id": "",
        "kch": "",
        "kc": "",
        "id": "",
        "_search": "false",
        "nd": "1796116500000",
        "queryModel.showCount": "100",
        "queryModel.currentPage": "1",
        "queryModel.sortName": "",
        "queryModel.sortOrder": "asc",
    }
    resp = c.post(EXAM_PAGE, params={"doType": "query", "gnmkdm": "N358105"}, data=payload)
    ctype = (resp.headers.get("content-type") or "").split(";")[0]
    print(f"查询: {resp.status_code}  {ctype}  {len(resp.content)}B  {resp.url}")

    text = resp.text
    (OUT / "exam_result.txt").write_text(text, encoding="utf-8")

    if "text/html" in ctype:
        print("返回的是 HTML (可能被踢回登录页), 前 400 字符:")
        print(text[:400])
        return

    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        print("不是 JSON, 前 400 字符:")
        print(text[:400])
        return

    items = data.get("items") or data.get("data") or []
    print(f"记录数: {data.get('totalResult', len(items))}\n")
    if not items:
        print("该学期没有考试安排")
        return

    keys = [k for k, _ in FIELDS]
    labels = [v for _, v in FIELDS]
    print("  ".join(f"{label:<12}" for label in labels))
    print("-" * 110)
    for item in items:
        row = [str(item.get(k, "") or "")[:12] for k in keys]
        print("  ".join(f"{cell:<12}" for cell in row))


if __name__ == "__main__":
    main()
