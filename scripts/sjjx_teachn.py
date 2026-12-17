"""抓 /teachn/ 下的核心页面: 实验课表 / 实验教学 / 实验选课 / 成绩.

先打印左侧菜单的真实 文字->链接 映射, 再逐个抓页面并输出表格结构.
"""

from __future__ import annotations

import re

from campus.adapters.sjjx import session as sj

BASE = "https://sjjx.dean.swust.edu.cn"

A_RE = re.compile(
    r"<a\b[^>]*\bhref\s*=\s*[\"']([^\"']+)[\"'][^>]*>([\s\S]*?)</a>", re.I
)
TITLE_RE = re.compile(r"<title>(.*?)</title>", re.I | re.S)

PAGES = [
    ("实验教学", f"{BASE}/teachn/teachnAction/index.action"),
    ("实验课表", f"{BASE}/teachn/teachnAction/timetable.action"),
    ("实验选课", f"{BASE}/teachn/teachnAction/selCourse.action"),
    ("成绩查询", f"{BASE}/teachn/teachnAction/bookScore.action"),
]


def strip_tags(html: str) -> str:
    text = re.sub(r"<script[\s\S]*?</script>", " ", html, flags=re.I)
    text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def show_menu(client) -> None:
    resp = client.get(f"{BASE}/aexp/stuLeft.jsp")
    print("===== 左侧菜单 =====")
    for href, label in A_RE.findall(resp.text):
        text = strip_tags(label)
        if text:
            print(f"  {text:12}  ->  {href}")
    print()


def show_tables(html: str, limit: int = 6) -> None:
    tables = re.findall(r"<table\b[\s\S]*?</table>", html, re.I)
    print(f"  表格数: {len(tables)}")
    for i, table in enumerate(tables[:limit]):
        rows = re.findall(r"<tr\b[\s\S]*?</tr>", table, re.I)
        if not rows:
            continue
        print(f"    [表{i}] {len(rows)} 行")
        for row in rows[:3]:
            cells = re.findall(r"<t[dh]\b[^>]*>([\s\S]*?)</t[dh]>", row, re.I)
            values = [strip_tags(c)[:24] for c in cells]
            if any(values):
                print(f"      {values}")


def main() -> None:
    client = sj.load_client()
    if client is None:
        print("没有有效会话, 先跑 sjjx_via_cas.py")
        return

    show_menu(client)

    for name, url in PAGES:
        print(f"===== {name}  {url} =====")
        try:
            resp = client.get(url, follow_redirects=True)
        except Exception as exc:
            print(f"  失败: {type(exc).__name__}: {exc}\n")
            continue

        print(f"  HTTP {resp.status_code}  最终 {resp.url}  {len(resp.text)} 字符")
        title = TITLE_RE.search(resp.text)
        if title:
            print(f"  title: {title.group(1).strip()}")
        if 'window.location="login.jsp"' in resp.text or "authserver" in str(resp.url):
            print("  >>> 这个应用没有登录态, 需要单独处理")
        show_tables(resp.text)
        text = strip_tags(resp.text)
        print(f"  文本前 400: {text[:400]}")
        print()


if __name__ == "__main__":
    main()
