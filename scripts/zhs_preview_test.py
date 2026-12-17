"""测试未完成作业的 testDetail 结果页是否可只读预览."""

from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".auth" / "zhihuishu" / "state.json"
OUT = ROOT / "data" / "raw" / "zhihuishu" / "preview_test"
OUT.mkdir(parents=True, exist_ok=True)

URL = (
    "https://ai-smart-course-student-pro.zhihuishu.com/testDetail/"
    "2083547319324798976/240167/4575592/463044682/903250?examType=0"
    "&mapUid=1987785294785851392&currentLabel=0"
)

captured: list[dict] = []


def on_response(resp) -> None:
    u = resp.url
    if not any(k in u for k in ("openExamDetail", "getExamQuestionInfo", "getExamTestUserInfo",
                                "getAnswerSheetInformation", "start-pull-paper", "openExam")):
        return
    try:
        body = resp.text()
    except Exception:
        body = ""
    captured.append({"method": resp.request.method, "url": u, "body": body})
    print(f"{resp.request.method} {resp.status} {len(body)}B {u[:130]}")
    print("   ", body[:400])


with sync_playwright() as pw:
    b = pw.chromium.launch(headless=True)
    ctx = b.new_context(storage_state=str(STATE))
    page = ctx.new_page()
    page.on("response", on_response)
    page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(9000)

    print("\nURL:", page.url)
    print("文字:", page.inner_text("body")[:1200].replace("\n", " | "))
    btns = page.evaluate(
        """() => [...document.querySelectorAll('.info-btn, .el-button, button')]
            .map(e => (e.innerText || '').trim()).filter(Boolean)"""
    )
    print("按钮:", btns)

    (OUT / "captured.json").write_text(json.dumps(captured, ensure_ascii=False, indent=2), encoding="utf-8")
    (OUT / "page.html").write_text(page.content(), encoding="utf-8")
    print(f"\n已存: {OUT}")
    ctx.close()
    b.close()
