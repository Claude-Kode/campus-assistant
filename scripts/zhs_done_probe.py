"""智慧树课程作业页: 点「已完成」标签, 看能否只读看到题目.

用法:
    uv run python scripts/zhs_done_probe.py
"""

from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".auth" / "zhihuishu" / "state.json"
OUT = ROOT / "data" / "raw" / "zhihuishu" / "done_probe"
OUT.mkdir(parents=True, exist_ok=True)

TASK_URL = "https://ai-smart-course-student-pro.zhihuishu.com/singleCourse/taskAndExam/2083547319324798976/240167?mapUid=1987785294785851392"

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


with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True)
    ctx = browser.new_context(storage_state=str(STATE))
    page = ctx.new_page()
    page.on("response", on_response)
    page.goto(TASK_URL, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(9000)

    clicked = page.evaluate(
        """
        () => {
          const isVisible = el => {
            const r = el.getBoundingClientRect();
            const s = getComputedStyle(el);
            return r.width > 0 && r.height > 0 && s.display !== 'none' && s.visibility !== 'hidden';
          };
          const tabs = [...document.querySelectorAll('div,span,li,a,button')].filter(el =>
            isVisible(el) && (el.innerText || '').trim() === '已完成' && (el.innerText || '').length < 10
          );
          if (!tabs.length) return {err: 'no tab'};
          tabs[tabs.length - 1].click();
          return {ok: true, count: tabs.length};
        }
        """
    )
    print("点已完成:", clicked)
    page.wait_for_timeout(9000)
    print("\n--- 页面文字 ---")
    print(page.inner_text("body")[:2500])

    # 把所有 "查看" / "详情" 按钮列出来
    btns = page.evaluate(
        """
        () => {
          const out = [];
          document.querySelectorAll('div,span,button,a').forEach(el => {
            const r = el.getBoundingClientRect();
            const t = (el.innerText || '').trim();
            if (r.width > 0 && r.height > 0 && t && t.length < 20) out.push(t);
          });
          return [...new Set(out)];
        }
        """
    )
    print("\n--- 可见短文本 ---")
    print(btns[:80])

    (OUT / "captured.json").write_text(json.dumps(captured, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "page.html").write_text(page.content(), encoding="utf-8")
    print(f"\n已存: {OUT}")
    ctx.close()
    browser.close()
