"""探测 U+ 作业详情页的路由和接口.

打开课程 -> 找作业入口 -> 点第一个作业, 记录 URL 和 XHR.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

_PROJECT = Path(__file__).resolve().parent.parent
if str(_PROJECT) not in sys.path:
    sys.path.insert(0, str(_PROJECT))
from campus import settings
from campus.config import AUTH_DIR, RAW_DIR

PROFILE = AUTH_DIR / "uplus"
OUT = RAW_DIR / "uplus"
OUT.mkdir(parents=True, exist_ok=True)

ENTRY = settings.url("uplus").rstrip("/") + "/course/student/group"
COURSE = "计算机系统基础"
calls: list[dict] = []

with sync_playwright() as pw:
    ctx = pw.chromium.launch_persistent_context(
        user_data_dir=str(PROFILE), headless=True,
        viewport={"width": 1440, "height": 1000}, locale="zh-CN",
        args=["--disable-blink-features=AutomationControlled"],
        ignore_default_args=["--enable-automation"],
    )
    page = ctx.pages[0] if ctx.pages else ctx.new_page()

    def on_response(resp) -> None:
        url = resp.url
        if any(url.lower().endswith(x) for x in (".js", ".css", ".png", ".jpg", ".svg", ".woff", ".woff2")):
            return
        if "/api/" not in url:
            return
        try:
            body = resp.text()
        except Exception:
            body = ""
        calls.append({"method": resp.request.method, "url": resp.url,
                      "post": resp.request.post_data, "status": resp.status,
                      "body": body[:1500]})

    page.on("response", on_response)
    page.goto(ENTRY, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(6000)
    print("list url:", page.url)

    # 点课程卡片
    clicked = page.evaluate(
        """(name) => {
          const els = [...document.querySelectorAll('*')].filter(el => {
            const t = (el.innerText || '').trim();
            const r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0 && t.includes(name) && t.length < 120;
          });
          if (!els.length) return false;
          els[els.length - 1].click();
          return true;
        }""",
        COURSE,
    )
    print("click course:", clicked)
    page.wait_for_timeout(7000)
    print("course url:", page.url)
    page.screenshot(path=str(OUT / "course.png"), full_page=False)

    # 找作业入口
    tabs = page.evaluate(
        """() => [...document.querySelectorAll('*')]
          .filter(el => {
            const t = (el.innerText || '').trim();
            const r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0 && ['作业','作业列表','任务'].includes(t);
          })
          .map(el => ({tag: el.tagName, cls: (el.className||'').toString().slice(0,50), text: el.innerText.trim()}))"""
    )
    print("tabs:", json.dumps(tabs, ensure_ascii=False))

    for label in ("作业", "作业列表"):
        ok = page.evaluate(
            """(label) => {
              const els = [...document.querySelectorAll('*')].filter(el => {
                const t = (el.innerText || '').trim();
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0 && t === label;
              });
              if (!els.length) return false;
              els[0].click();
              return true;
            }""",
            label,
        )
        if ok:
            print("click tab:", label)
            page.wait_for_timeout(5000)
            break

    page.screenshot(path=str(OUT / "homework_list.png"), full_page=False)
    print("hw url:", page.url)

    # 点第一个作业
    ok = page.evaluate(
        """() => {
          const els = [...document.querySelectorAll('*')].filter(el => {
            const t = (el.innerText || '').trim();
            const r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0 && /实验|作业|报告/.test(t) && t.length < 40;
          });
          if (!els.length) return false;
          els[0].click();
          return true;
        }"""
    )
    print("click homework:", ok)
    page.wait_for_timeout(6000)
    print("detail url:", page.url)
    page.screenshot(path=str(OUT / "homework_detail.png"), full_page=False)

    (OUT / "calls.json").write_text(json.dumps(calls, ensure_ascii=False, indent=2), encoding="utf-8")
    print("calls:", len(calls))
    for call in calls[-12:]:
        print(" ", call["method"], call["status"], call["url"][:120])
    ctx.close()
