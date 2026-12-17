"""直接打开智慧树作业结果页, 抓题目接口.

用法:
    uv run python scripts/zhs_testdetail_probe.py <testDetail URL>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".auth" / "zhihuishu" / "state.json"
OUT = ROOT / "data" / "raw" / "zhihuishu" / "testdetail"
OUT.mkdir(parents=True, exist_ok=True)

URL = sys.argv[1] if len(sys.argv) > 1 else (
    "https://ai-smart-course-student-pro.zhihuishu.com/testDetail/"
    "2083547319324798976/240167/4309332/417105987/822995?examType=0&mapUid=1987785294785851392&currentLabel=1"
)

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
    if "json" not in (resp.headers.get("content-type") or "") and len(body) < 100:
        return
    captured.append(
        {"url": url, "method": req.method, "post_data": req.post_data, "status": resp.status, "body": body}
    )


with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True)
    ctx = browser.new_context(storage_state=str(STATE))
    page = ctx.new_page()
    page.on("response", on_response)
    page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(12000)

    print("URL:", page.url)
    print("\n--- 页面文字 ---")
    print(page.inner_text("body")[:3000])

    (OUT / "captured.json").write_text(json.dumps(captured, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "page.html").write_text(page.content(), encoding="utf-8")
    print(f"\n已存: {OUT}")
    ctx.close()
    browser.close()
