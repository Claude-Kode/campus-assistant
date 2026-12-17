"""学习通作业采集.

数据源: https://mooc1-2.chaoxing.com/mooc-ans/work/stu-work
学生端移动页面, 无参数时返回当前账号的待办作业 + 最近完成.
"""

from __future__ import annotations

import json
from datetime import datetime

from playwright.sync_api import sync_playwright

from campus import settings
from campus.config import AUTH_DIR

PROFILE = AUTH_DIR / "chaoxing"
STATE = PROFILE / "state.json"

WORK_URL = settings.url("chaoxing_work")
COURSES_URL = settings.url("chaoxing_courses")
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


class NeedsLogin(RuntimeError):
    """学习通登录态失效."""


def _context(pw):
    if not STATE.exists():
        raise NeedsLogin("没有学习通登录态, 先跑 campus cx login")
    browser = pw.chromium.launch(headless=True)
    ctx = browser.new_context(
        storage_state=str(STATE),
        viewport={"width": 1400, "height": 900},
        locale="zh-CN",
        user_agent=UA,
    )
    return browser, ctx


def _course_info(page) -> dict[str, dict]:
    """courseId -> {name, url}. url 是课程主页直通链接 (stucoursemiddle)."""
    try:
        page.goto(COURSES_URL, wait_until="domcontentloaded", timeout=45_000)
        page.wait_for_timeout(4500)
        rows = page.evaluate(
            """() => [...document.querySelectorAll('a[href*="stucoursemiddle"]')].map(a => {
                 const m = (a.href || '').match(/courseid=(\\d+)/);
                 const t = (a.innerText || '').trim().replace(/\\s+/g, ' ');
                 return {id: m ? m[1] : '', name: t, url: a.href || ''};
               })"""
        )
    except Exception:
        return {}
    out: dict[str, dict] = {}
    for row in rows:
        cid = row.get("id") or ""
        if not cid:
            continue
        entry = out.setdefault(cid, {"name": "", "url": row.get("url") or ""})
        if row.get("name") and not entry["name"]:
            entry["name"] = row["name"]
        if row.get("url") and not entry["url"]:
            entry["url"] = row["url"]
    return out




def collect() -> list[dict]:
    if not STATE.exists():
        raise NeedsLogin("没有学习通登录态, 先跑 campus cx login")

    with sync_playwright() as pw:
        browser, ctx = _context(pw)
        page = ctx.new_page()
        page.goto(WORK_URL, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(6000)

        if "passport" in page.url or "login" in page.url:
            browser.close()
            raise NeedsLogin("学习通登录态失效, 先跑 campus cx login")

        course_info = _course_info(page)

        page.goto(WORK_URL, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(6000)
        for _ in range(4):
            page.mouse.wheel(0, 3000)
            page.wait_for_timeout(900)

        rows = page.evaluate(
            """() => [...document.querySelectorAll('#content li')].map(li => {
                 const ps = li.querySelectorAll('p');
                 const spans = li.querySelectorAll('div[role=option] > span');
                 return {name: (ps[0]?.innerText || '').trim(),
                         status: (spans[0]?.innerText || '').trim(),
                         course: (spans[1]?.innerText || '').trim(),
                         data: li.getAttribute('data') || ''};
               })"""
        )
        browser.close()

    items: list[dict] = []
    for row in rows:
        name = row.get("name") or ""
        if not name:
            continue
        status = row.get("status") or ""
        if "未提交" not in status:
            continue
        course_id = ""
        if "courseId=" in row.get("data", ""):
            course_id = row["data"].split("courseId=")[1].split("&")[0]
        info = course_info.get(course_id) or {}
        course = info.get("name") or row.get("course", "").strip("《》")
        course_url = info.get("url") or WORK_URL
        items.append(
            {
                "platform": "chaoxing",
                "course": course or "学习通",
                "title": name,
                "due": None,
                "status": row.get("status") or "",
                "url": row.get("data") or course_url,
                "list_url": course_url,
            }
        )
    return items


def dump(items: list[dict], path) -> None:
    payload = {
        "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "items": items,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
