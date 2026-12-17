"""学堂在线课程与作业采集.

数据源:
    我的课程   https://www.xuetangx.com/my-courses/current
    课程学习   https://www.xuetangx.com/learn/space/{sign}/{sign}/{cid}

课程列表从 Vue 组件的数据里取 (sku / course_sign / classroom_id).
学习页左侧大纲给出章节 -> 节点 (视频/图文/作业/考试/讨论) 和完成状态.

注意: "免费试学" 课程只有第一章解锁, 后面的作业节点会显示未完成,
但实际上是要学币兑换, 不能直接做. 采集时单独标记.
"""

from __future__ import annotations

import json
from datetime import datetime

from playwright.sync_api import sync_playwright

from campus import settings
from campus.config import AUTH_DIR

PROFILE = AUTH_DIR / "xuetangx"
STATE = PROFILE / "state.json"

COURSES = settings.url("xuetangx_courses")
LEARN = settings.url("xuetangx_learn")
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


class NeedsLogin(RuntimeError):
    """学堂在线登录态失效."""


def _context(pw):
    if not STATE.exists():
        raise NeedsLogin("没有学堂在线登录态, 先跑 campus xtx login")
    browser = pw.chromium.launch(
        headless=True,
        args=["--force-device-scale-factor=1", "--disable-blink-features=AutomationControlled"],
    )
    ctx = browser.new_context(
        storage_state=str(STATE),
        viewport={"width": 1440, "height": 1000},
        locale="zh-CN",
        user_agent=UA,
    )
    return browser, ctx


def _courses(page) -> list[dict]:
    page.goto(COURSES, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(8000)
    if page.locator("span.h_login_login").count() > 0:
        raise NeedsLogin("学堂在线登录态失效, 先跑 campus xtx login")
    data = page.evaluate(
        """() => { const el = document.querySelector('.singleCourseWrap');
                   if (!el || !el.__vue__) return [];
                   const list = el.__vue__.$props?.listData || el.__vue__.$data?.listData || [];
                   return list.map(c => ({name: c.name, sign: c.course_sign,
                                          cid: c.classroom_id, end: c.class_end})); }"""
    )
    return data or []


def _outline(page, course: dict) -> dict:
    url = LEARN.format(sign=course["sign"], cid=course["cid"])
    page.goto(url, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(8000)
    body = page.inner_text("body")

    progress = ""
    idx = body.find("学习进度")
    if idx >= 0:
        progress = body[idx:idx + 40].replace("\n", " ").strip()

    locked = "需使用学币兑换" in body or "试学" in body[:300]
    nodes = page.evaluate(
        """() => {
             const out = [];
             let chap = '';
             for (const el of document.querySelectorAll('.menu-title, .menu-content-item[id^=unit-item-]')) {
               if (el.classList.contains('menu-title')) {
                 chap = (el.innerText||'').trim().replace(/\\s+/g, ' ');
               } else {
                 out.push({chap,
                           type: (el.querySelector('.item-type')?.innerText||'').trim(),
                           name: (el.querySelector('.item-name')?.innerText||'').trim(),
                           done: !!el.querySelector('.item-status .is-finish'),
                           id: el.id.replace('unit-item-','')});
               }
             }
             return out;
           }"""
    )
    return {
        "name": course["name"],
        "sign": course["sign"],
        "cid": course["cid"],
        "end": course.get("end"),
        "progress": progress,
        "locked": locked,
        "nodes": nodes,
        "url": settings.url("xuetangx_course").format(
            sign=course["sign"], cid=course["cid"]
        ),
    }


def collect() -> list[dict]:
    """返回未完成的作业/考试节点, 每条带课程和学习页链接."""
    with sync_playwright() as pw:
        browser, ctx = _context(pw)
        page = ctx.new_page()
        courses = _courses(page)
        items: list[dict] = []
        for course in courses:
            if not course.get("sign") or not course.get("cid"):
                continue
            try:
                detail = _outline(page, course)
            except Exception:
                continue
            if detail["locked"]:
                # 试学课程: 未解锁节点不算待办, 但记一条提示
                items.append(
                    {
                        "platform": "xuetangx",
                        "course": detail["name"],
                        "title": "课程未解锁 (需学币兑换)",
                        "due": None,
                        "status": "试学",
                        "url": detail["url"],
                        "list_url": detail["url"],
                        "locked": True,
                    }
                )
                continue
            for node in detail["nodes"]:
                if node["done"] or node["type"] not in ("作业", "考试"):
                    continue
                items.append(
                    {
                        "platform": "xuetangx",
                        "course": detail["name"],
                        "title": f"{node['chap']} {node['name']}".strip(),
                        "due": None,
                        "status": "未完成",
                        "url": detail["url"],
                        "list_url": detail["url"],
                        "kind": node["type"],
                    }
                )
        browser.close()
    return items


def dump(items: list[dict], path) -> None:
    payload = {
        "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "items": items,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
