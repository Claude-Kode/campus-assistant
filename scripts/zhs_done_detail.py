"""点开一道已完成的作业, 抓题目/答案接口.

用法:
    uv run python scripts/zhs_done_detail.py "3.5 二维随机变量函数的分布"
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".auth" / "zhihuishu" / "state.json"
OUT = ROOT / "data" / "raw" / "zhihuishu" / "done_detail"
OUT.mkdir(parents=True, exist_ok=True)

TASK_URL = "https://ai-smart-course-student-pro.zhihuishu.com/singleCourse/taskAndExam/2083547319324798976/240167?mapUid=1987785294785851392"
TARGET = sys.argv[1] if len(sys.argv) > 1 else "3.5 二维随机变量函数的分布"

captured: list[dict] = []


def on_response(resp) -> None:
    url = resp.url
    if any(url.lower().endswith(x) for x in (".js", ".css", ".png", ".jpg", ".svg", ".woff", ".woff2", ".gif")):
        return
    req = resp.request
    try:
        body = resp.text()
    except Exception:
        body = ""
    if len(body) < 60:
        return
    captured.append(
        {"url": url, "method": req.method, "post_data": req.post_data, "status": resp.status, "body": body}
    )


def attach(page) -> None:
    page.on("response", on_response)


with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True)
    ctx = browser.new_context(storage_state=str(STATE))
    page = ctx.new_page()
    attach(page)
    page.goto(TASK_URL, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(9000)

    page.evaluate(
        """
        () => {
          const isVisible = el => {
            const r = el.getBoundingClientRect();
            const s = getComputedStyle(el);
            return r.width > 0 && r.height > 0 && s.display !== 'none' && s.visibility !== 'hidden';
          };
          const tabs = [...document.querySelectorAll('div,span,li,a,button')].filter(el =>
            isVisible(el) && (el.innerText || '').trim() === '已完成'
          );
          if (tabs.length) tabs[tabs.length - 1].click();
        }
        """
    )
    page.wait_for_timeout(8000)

    clicked = page.evaluate(
        """
        (target) => {
          const isVisible = el => {
            const r = el.getBoundingClientRect();
            const s = getComputedStyle(el);
            return r.width > 0 && r.height > 0 && s.display !== 'none' && s.visibility !== 'hidden';
          };
          const cards = [...document.querySelectorAll('div,li')].filter(el => {
            const t = (el.innerText || '').trim();
            return isVisible(el) && t.includes(target) && t.length < 300;
          });
          if (!cards.length) return {err: 'card not found'};
          const card = cards[cards.length - 1];
          card.click();
          return {ok: true, text: card.innerText.replace(/\\n/g, ' | ').slice(0, 160)};
        }
        """,
        TARGET,
    )
    print("点击:", clicked)
    page.wait_for_timeout(1200)

    for p in ctx.pages:
        if p is not page:
            attach(p)
            print("新标签:", p.url)

    page.wait_for_timeout(12000)
    for p in ctx.pages:
        print(f"\n=== {p.url} ===")
        try:
            print(p.inner_text("body")[:2200])
        except Exception as exc:
            print("读取失败:", exc)
        try:
            (OUT / f"page_{abs(hash(p.url)) % 10000}.html").write_text(p.content(), encoding="utf-8")
        except Exception:
            pass

    (OUT / "captured.json").write_text(json.dumps(captured, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n已存: {OUT}")
    ctx.close()
    browser.close()
