"""对分易作业采集.

流程: 登录态 -> 课程中心 -> 逐门课 hover 翻转 -> 点"作业" -> 解析表格.
"""

from __future__ import annotations

import json
from datetime import datetime

from playwright.sync_api import sync_playwright

from campus import credentials
from campus import settings
from campus.config import AUTH_DIR

PROFILE = AUTH_DIR / "duifene"
STATE = PROFILE / "state.json"

CENTER = settings.url("duifene_center")
WORK = settings.url("duifene_work")
HOME = settings.url("duifene")
_CREDS = credentials.get("duifene")
PHONE = _CREDS["phone"]
PASSWORD = _CREDS["password"]
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


class NeedsLogin(RuntimeError):
    """对分易登录态失效."""


def _context(pw):
    if not PROFILE.exists():
        raise NeedsLogin("没有对分易登录态, 先跑 campus dfn login")
    ctx = pw.chromium.launch_persistent_context(
        user_data_dir=str(PROFILE),
        headless=True,
        viewport={"width": 1400, "height": 900},
        locale="zh-CN",
        user_agent=UA,
        args=["--disable-blink-features=AutomationControlled"],
        ignore_default_args=["--enable-automation"],
    )
    return ctx


def _courses(page) -> list[dict]:
    return page.evaluate(
        """() => [...document.querySelectorAll('.nameOut')].map(n => {
             const root = n.closest('.module') || n.parentElement;
             const mod = root.querySelector('.module');
             const id = (mod && mod.dataset.id) || '';
             return {name: (n.innerText || '').trim(), id};
           }).filter(x => x.id)"""
    )


def _enter(page, course: dict) -> bool:
    page.goto(CENTER, wait_until="domcontentloaded", timeout=45_000)
    page.wait_for_timeout(2800)
    box = page.evaluate(
        """(key) => { const n = [...document.querySelectorAll('.nameOut')]
                        .find(e => (e.innerText||'').includes(key));
                     if (!n) return null;
                     const r = n.getBoundingClientRect();
                     return {x: r.x + r.width/2, y: r.y + r.height/2}; }""",
        course["name"],
    )
    if not box:
        return False
    page.mouse.move(box["x"], box["y"])
    page.wait_for_timeout(1400)
    return bool(
        page.evaluate(
            """(key) => { const n = [...document.querySelectorAll('.nameOut')]
                            .find(e => (e.innerText||'').includes(key));
                         if (!n) return false;
                         const root = n.closest('.module') || n.parentElement;
                         const hw = [...root.querySelectorAll('.divBlock')]
                                      .find(e => (e.innerText||'').trim() === '作业');
                         if (!hw) return false;
                         hw.click(); return true; }""",
            course["name"],
        )
    )


def _rows(page) -> list[dict]:
    return page.evaluate(
        """() => [...document.querySelectorAll('#mainBody tr[data-hwid]')].map(tr => ({
             id: tr.dataset.hwid,
             title: (tr.querySelector('.hwName')?.innerText || '').trim(),
             types: [...tr.querySelectorAll('.hwType > div')].map(d => (d.innerText||'').trim()),
             due: tr.dataset.enddate || '',
             submitted: tr.dataset.issubmit === '1',
             overdue: tr.dataset.overdue === '1',
             late_ok: tr.dataset.overdue === '0',
           }))"""
    )


def _logged_in(page) -> bool:
    try:
        body = page.inner_text("body")
    except Exception:
        return False
    return "登录超时" not in body and "同学" in body[:400]


def _login(page) -> bool:
    """在当前 context 里完成登录."""
    page.goto(HOME, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(3000)
    page.click("#btnLogin")
    page.wait_for_timeout(1200)
    page.fill("#topLogin_tbLoginName", PHONE)
    page.fill("#topLogin_tbPassword", PASSWORD)
    page.click(".btnlogin")
    page.wait_for_timeout(6000)
    page.goto(CENTER, wait_until="domcontentloaded", timeout=45_000)
    page.wait_for_timeout(3000)
    return _logged_in(page)


def collect() -> list[dict]:
    if not PROFILE.exists():
        raise NeedsLogin("没有对分易登录态, 先跑 campus dfn login")

    with sync_playwright() as pw:
        ctx = _context(pw)
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(CENTER, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(3500)

        if not _logged_in(page):
            print("对分易会话过期, 自动重新登录", flush=True)
            if not _login(page):
                ctx.close()
                raise NeedsLogin("对分易登录失败, 先跑 campus dfn login")

        courses = _courses(page)
        items: list[dict] = []
        for course in courses:
            try:
                if not _enter(page, course):
                    continue
                page.wait_for_timeout(3500)
                rows = _rows(page)
            except Exception:
                continue
            for row in rows:
                items.append(
                    {
                        "platform": "duifene",
                        "course": course["name"],
                        "title": row["title"],
                        "due": row["due"] or None,
                        "status": "已交" if row["submitted"] else "未提交",
                        "score": None,
                        "url": WORK,
                        "list_url": CENTER,
                        "submitted": row["submitted"],
                    }
                )
        ctx.close()
    return items


def dump(items: list[dict], path) -> None:
    payload = {
        "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "items": items,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
