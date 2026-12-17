"""检查实验课表分页参数是否生效."""

from __future__ import annotations

import re

from campus.adapters.sjjx import session as sj

BASE = "https://sjjx.dean.swust.edu.cn/teachn/teachnAction/index.action"


def first_project(html: str) -> str:
    for table in re.findall(r"<table\b[\s\S]*?</table>", html, re.I):
        if "项目名称" not in table:
            continue
        rows = re.findall(r"<tr\b[\s\S]*?</tr>", table, re.I)
        if len(rows) < 2:
            return "(空)"
        cells = re.findall(r"<t[hd][^>]*>([\s\S]*?)</t[hd]>", rows[1], re.I)
        text = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)).strip() for c in cells]
        return " | ".join(text[:3])
    return "(没有实验表)"


def main() -> None:
    client = sj.load_client()
    if client is None:
        print("没有会话")
        return

    for page in range(0, 6):
        params = {
            "page.pageNum": str(page),
            "currTeachCourseCode": "",
            "currWeek": "",
            "currYearterm": "2026-2027-1",
        }
        resp = client.get(BASE, params=params)
        print(f"pageNum={page}  {resp.status_code}  {len(resp.text)}B  {first_project(resp.text)[:90]}")

    print("\n--- 用 POST 试 ---")
    for page in range(0, 3):
        resp = client.post(
            BASE,
            data={
                "page.pageNum": str(page),
                "currTeachCourseCode": "",
                "currWeek": "",
                "currYearterm": "2026-2027-1",
            },
        )
        print(f"POST pageNum={page}  {resp.status_code}  {first_project(resp.text)[:90]}")


if __name__ == "__main__":
    main()
