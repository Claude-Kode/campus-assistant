"""按 examloop 解析页 URL 抓题目 (适用于已开始/已提交的作业).

用法:
    uv run python scripts/zhs_scrape_paper.py <examTestId> <paperId> <taskId> <标题>
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".auth" / "zhihuishu" / "state.json"
OUT = ROOT / "data" / "out" / "zhihuishu-probability"
OUT.mkdir(parents=True, exist_ok=True)

COURSE_ID = "2083547319324798976"
EXAM_TEST_ID = sys.argv[1] if len(sys.argv) > 1 else "4575592"
PAPER_ID = sys.argv[2] if len(sys.argv) > 2 else "463044682"
TASK_ID = sys.argv[3] if len(sys.argv) > 3 else "903250"
TITLE = sys.argv[4] if len(sys.argv) > 4 else "7.1 假设检验"

URL = f"https://examloop.zhihuishu.com/exam/{EXAM_TEST_ID}/{COURSE_ID}/2/{PAPER_ID}?examPaperId={PAPER_ID}"
questions: list[dict] = []


def on_response(resp) -> None:
    if "getExamQuestionInfo" not in resp.url:
        return
    try:
        data = resp.json().get("data") or {}
    except Exception:
        return
    if data.get("id"):
        questions.append(data)


with sync_playwright() as pw:
    b = pw.chromium.launch(headless=True)
    ctx = b.new_context(storage_state=str(STATE))
    page = ctx.new_page()
    page.on("response", on_response)
    page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(7000)

    text = page.inner_text("body")
    print("页面:", text[:200].replace("\n", " | "))

    for i in range(1, 41):
        clicked = page.evaluate(
            """(i) => {
              const btns = [...document.querySelectorAll('button')].filter(el => {
                const t = (el.innerText || '').trim();
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0 && t === String(i);
              });
              if (!btns.length) return false;
              btns[btns.length - 1].click();
              return true;
            }""",
            i,
        )
        if not clicked:
            break
        page.wait_for_timeout(600)

    seen, unique = set(), []
    for q in questions:
        if q["id"] in seen:
            continue
        seen.add(q["id"])
        unique.append(q)

    print(f"抓到 {len(unique)} 题")
    (OUT / f"pending_{TASK_ID}.json").write_text(json.dumps(unique, ensure_ascii=False, indent=2), encoding="utf-8")
    print("已存:", OUT / f"pending_{TASK_ID}.json")
    ctx.close()
    b.close()
