"""U+ 作业接口尝试: 用 token 直接调 /api/course/homeworks/published/student.

用法:
    uv run python scripts/uplus_homework.py
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".auth" / "uplus" / "state.json"
BASE = "http://10.10.15.34"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


def build_client() -> httpx.Client:
    client = httpx.Client(
        base_url=BASE,
        timeout=25.0,
        follow_redirects=True,
        headers={
            "User-Agent": UA,
            "Accept": "application/json, text/plain, */*",
            "Referer": f"{BASE}/course/student/group",
        },
    )
    data = json.loads(STATE.read_text(encoding="utf-8"))
    for c in data.get("cookies", []):
        if c.get("value"):
            client.cookies.set(
                c["name"], c["value"],
                domain=c.get("domain") or "", path=c.get("path") or "/",
            )
    return client


def find_token(node, depth=0) -> str | None:
    if depth > 4:
        return None
    if isinstance(node, dict):
        for key in ("token", "accessToken", "access_token", "qucToken"):
            value = node.get(key)
            if isinstance(value, str) and len(value) > 10:
                return value
        for value in node.values():
            found = find_token(value, depth + 1)
            if found:
                return found
    elif isinstance(node, list):
        for value in node:
            found = find_token(value, depth + 1)
            if found:
                return found
    return None


def main() -> None:
    client = build_client()

    print("=== 1. session/token ===")
    resp = client.get("/api/base/session/token")
    print(f"HTTP {resp.status_code}  {len(resp.content)}B")
    try:
        data = resp.json()
        print("顶层键:", list(data)[:10])
        token = find_token(data)
        print("token:", (token[:24] + "...") if token else "没找到")
    except Exception:
        print(resp.text[:200])
        return

    headers = {"X-Access-Token": token} if token else {}

    print("\n=== 2. 课程列表 ===")
    courses = client.get("/api/course/courses/v1/study", params={"types": "Theory,Train"}, headers=headers)
    print(f"HTTP {courses.status_code}  {len(courses.content)}B")
    course_ids: list[str] = []
    try:
        payload = courses.json()
        items = payload.get("data") or payload.get("rt") or []
        if isinstance(items, dict):
            items = items.get("list") or items.get("records") or []
        if isinstance(items, list) and items:
            print("  课程字段:", list(items[0])[:16])
            for item in items[:6]:
                cid = item.get("id") or item.get("courseId")
                course_ids.append(cid)
                print("  -", item.get("name") or item.get("courseName"), "|", item.get("term"), "| id:", cid)
    except Exception:
        print(courses.text[:200])

    print("\n=== 3. 作业列表 ===")
    for path in (
        "/api/course/homeworks/published/student",
        "/api/course/homeworks/published",
    ):
        try:
            r = client.get(path, headers=headers, params={"pageSize": 50, "pageNum": 1})
            print(f"{path}  HTTP {r.status_code}  {len(r.content)}B  {r.headers.get('content-type','')}")
            print("  " + r.text[:400].replace("\n", " "))
        except Exception as exc:
            print(f"{path}  失败: {type(exc).__name__}: {exc}")

    if course_ids:
        print("\n=== 4. 带 courseId 拉作业 ===")
        from datetime import datetime

        for cid in course_ids[:3]:
            r = client.get(
                "/api/course/homeworks/published/student",
                headers=headers,
                params={"courseId": cid, "pageSize": 50, "pageNum": 1},
            )
            if r.status_code != 200:
                print(f"courseId={cid}  HTTP {r.status_code}")
                continue
            payload = r.json()
            items = payload.get("data") or []
            print(f"\n课程 {cid}:  {len(items)} 个作业")
            if items:
                dto_keys = list((items[0].get("homeworkDTO") or {}))[:20]
                print("  homeworkDTO 字段:", dto_keys)
            for item in items[:12]:
                due = item.get("endTime")
                due_text = (
                    datetime.fromtimestamp(due / 1000).strftime("%Y-%m-%d %H:%M")
                    if isinstance(due, (int, float)) and due > 0 else "-"
                )
                dto = item.get("homeworkDTO") or {}
                title = (
                    dto.get("name") or dto.get("title") or dto.get("homeworkName")
                    or item.get("homeworkName") or item.get("title") or "?"
                )
                remaining = (due / 1000 - 1796118000) / 86400 if isinstance(due, (int, float)) else 0
                print(f"    [{due_text}] 剩 {remaining:5.1f} 天  {title}")

    client.close()


if __name__ == "__main__":
    main()
