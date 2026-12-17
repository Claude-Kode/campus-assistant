"""点第一个「去完成」进入作业详情, 录下所有 XHR 并打印页面文字.

用法:
    uv run python scripts/zhs_task_probe.py [任务标题]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".auth" / "zhihuishu" / "state.json"
OUT = ROOT / "data" / "raw" / "zhihuishu" / "task_probe"
OUT.mkdir(parents=True, exist_ok=True)

TASK_URL = "https://ai-smart-course-student-pro.zhihuishu.com/singleCourse/taskAndExam/2083547319324798976/240167?mapUid=1987785294785851392"
TARGET = sys.argv[1] if len(sys.argv) > 1 else ""

captured: list[dict] = []


def attach(page, tag: str) -> None:
    def on_response(resp) -> None:
        url = resp.url.lower()
        if any(url.endswith(x) for x in (".js", ".css", ".png", ".jpg", ".svg", ".woff", ".woff2", ".gif")):
            return
        req = resp.request
        try:
            body = resp.text()
        except Exception:
            body = ""
        if len(body) < 60:
            return
        captured.append(
            {
                "page": tag,
                "url": resp.url,
                "method": req.method,
                "post_data": req.post_data,
                "status": resp.status,
                "body": body,
            }
        )
        print(f"[{tag}] {req.method} {resp.status} {len(body):>7}B  {resp.url[:140]}")

    page.on("response", on_response)


with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True)
    ctx = browser.new_context(storage_state=str(STATE))
    page = ctx.new_page()
    attach(page, "main")
    page.goto(TASK_URL, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(9000)

    def do_click():
        return page.evaluate(
            """
            (target) => {
              const isVisible = el => {
                const r = el.getBoundingClientRect();
                const s = getComputedStyle(el);
                return r.width > 0 && r.height > 0 && s.display !== 'none' && s.visibility !== 'hidden';
              };
              let scope = document;
              if (target) {
                const cards = [...document.querySelectorAll('*')].filter(el =>
                  isVisible(el) && (el.innerText || '').includes(target) && (el.innerText || '').length < 600
                );
                if (!cards.length) return {err: 'target not found'};
                scope = cards[cards.length - 1];
              }
              const btns = [...scope.querySelectorAll('div,span,button,a')].filter(el =>
                isVisible(el) && /^去完成$/.test((el.innerText || '').trim())
              );
              if (!btns.length) return {err: 'no button', text: (scope.innerText || '').slice(0, 120)};
              btns[0].click();
              return {ok: true, text: (scope.innerText || '').slice(0, 150)};
            }
            """,
            TARGET,
        )

    res = do_click()
    print("点击:", res)
    page.wait_for_timeout(1500)

    # 可能开了新标签
    for p in ctx.pages:
        if p is not page:
            attach(p, "child")
            print("子页面:", p.url)

    page.wait_for_timeout(12000)
    for p in ctx.pages:
        print(f"\n=== 页面 {p.url} ===")
        try:
            print(p.inner_text("body")[:1800])
        except Exception as exc:
            print("读取失败:", exc)
        (OUT / f"page_{abs(hash(p.url)) % 10000}.html").write_text(p.content(), encoding="utf-8")

    (OUT / "captured.json").write_text(json.dumps(captured, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n已存: {OUT}")
    ctx.close()
    browser.close()
