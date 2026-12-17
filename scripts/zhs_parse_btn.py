"""精确点 .info-btn 看作业解析是否加载题目."""

from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".auth" / "zhihuishu" / "state.json"
OUT = ROOT / "data" / "raw" / "zhihuishu" / "parse_detail"
URL = (
    "https://ai-smart-course-student-pro.zhihuishu.com/testDetail/"
    "2083547319324798976/240167/4309332/417105987/822995?examType=0&mapUid=1987785294785851392&currentLabel=1"
)

captured: list[dict] = []


def on_response(resp) -> None:
    u = resp.url
    if any(u.lower().endswith(x) for x in (".js", ".css", ".png", ".jpg", ".svg", ".woff", ".woff2")):
        return
    if resp.request.method == "OPTIONS":
        return
    body = ""
    try:
        body = resp.text()
    except Exception:
        pass
    captured.append(
        {"method": resp.request.method, "status": resp.status, "url": u, "body": body,
         "post": resp.request.post_data}
    )


with sync_playwright() as pw:
    b = pw.chromium.launch(headless=True)
    ctx = b.new_context(storage_state=str(STATE))
    page = ctx.new_page()
    page.on("response", on_response)
    page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(8000)

    n = page.evaluate(
        """() => {
          const btns = [...document.querySelectorAll('.info-btn')].filter(e => (e.innerText||'').includes('查看'));
          if (!btns.length) return -1;
          btns[0].click();
          return btns.length;
        }"""
    )
    print("info-btn 数量/点击:", n)
    page.wait_for_timeout(6000)
    print("URL:", page.url)
    print("弹层:", page.evaluate("""() => [...document.querySelectorAll('.el-overlay')].map(e => getComputedStyle(e).display)"""))
    print("页面文字:", page.inner_text("body")[:1500].replace("\n", " | "))

    print("\n--- 点击后题目相关请求 ---")
    for item in captured:
        if any(k in item["url"] for k in ("question", "paper", "exam", "answer", "parse")):
            print(item["method"], item["status"], len(item["body"]), item["url"][:150])
            print("    POST:", (item["post"] or "")[:160])
            print("    BODY:", item["body"][:250])

    (OUT / "captured_btn.json").write_text(json.dumps(captured, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "page_btn.html").write_text(page.content(), encoding="utf-8")
    print(f"\n已存: {OUT}")
    ctx.close()
    b.close()
