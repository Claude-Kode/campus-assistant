"""列出一个页面里所有可见链接和按钮文本, 用来找作业入口."""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".auth" / "zhihuishu" / "state.json"

URL = sys.argv[1] if len(sys.argv) > 1 else "https://onlineweb.zhihuishu.com/onlinestuh5"

with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True)
    ctx = browser.new_context(storage_state=str(STATE))
    page = ctx.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(9000)
    print("URL:", page.url)
    print("TITLE:", page.title())

    data = page.evaluate(
        """
        () => {
          const out = [];
          document.querySelectorAll('a, button, [role=button], .course-card, [class*=course]').forEach(el => {
            const r = el.getBoundingClientRect();
            if (r.width <= 0 || r.height <= 0) return;
            const t = (el.innerText || '').trim().replace(/\\s+/g, ' ').slice(0, 80);
            if (!t) return;
            out.push({
              tag: el.tagName,
              text: t,
              href: el.getAttribute('href') || '',
              cls: (el.className || '').toString().slice(0, 60),
            });
          });
          return out;
        }
        """
    )
    seen = set()
    for item in data:
        key = (item["text"], item["href"])
        if key in seen:
            continue
        seen.add(key)
        print(f"[{item['tag']}] {item['text']}  ->  {item['href']}  ({item['cls']})")

    print("\n--- 页面文字 ---")
    print(page.inner_text("body")[:1500])
    ctx.close()
    browser.close()
