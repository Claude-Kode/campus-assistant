"""直接打开智慧树解析页, 抓取所有题目 (题干/选项/答案/解析).

用法:
    uv run python scripts/zhs_questions.py <examTestId> <paperId> [courseId]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".auth" / "zhihuishu" / "state.json"
OUT = ROOT / "data" / "raw" / "zhihuishu" / "questions"
OUT.mkdir(parents=True, exist_ok=True)

COURSE_ID = "2083547319324798976"
EXAM_TEST_ID = sys.argv[1] if len(sys.argv) > 1 else "4309332"
PAPER_ID = sys.argv[2] if len(sys.argv) > 2 else "417105987"

URL = f"https://examloop.zhihuishu.com/exam/{EXAM_TEST_ID}/{COURSE_ID}/2/{PAPER_ID}?examPaperId={PAPER_ID}"

questions: list[dict] = []


def on_response(resp) -> None:
    if "getExamQuestionInfo" not in resp.url:
        return
    try:
        body = resp.json()
    except Exception:
        return
    data = body.get("data") or {}
    questions.append(data)
    print(f"捕获题目 {len(questions)}: id={data.get('id')} type={data.get('questionType')} "
          f"content={(data.get('content') or '')[:50]}")


with sync_playwright() as pw:
    b = pw.chromium.launch(headless=True)
    ctx = b.new_context(storage_state=str(STATE))
    page = ctx.new_page()
    page.on("response", on_response)
    page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(8000)
    print("URL:", page.url)
    print("TITLE:", page.title())
    print("文字:", page.inner_text("body")[:600].replace("\n", " | "))

    # 答题卡里的题号按钮
    nums = page.evaluate(
        """() => {
          const btns = [...document.querySelectorAll('*')].filter(el => {
            const t = (el.innerText || '').trim();
            const r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0 && /^\\d{1,2}$/.test(t) && el.children.length === 0;
          });
          return btns.map(el => ({tag: el.tagName, cls: (el.className||'').toString().slice(0,50), t: el.innerText.trim()}));
        }"""
    )
    print("题号候选:", nums[:20])

    # 逐个点击题号
    for i in range(1, 30):
        ok = page.evaluate(
            """(i) => {
              const btns = [...document.querySelectorAll('*')].filter(el => {
                const t = (el.innerText || '').trim();
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0 && t === String(i) && el.children.length === 0;
              });
              if (!btns.length) return false;
              btns[btns.length - 1].click();
              return true;
            }""",
            i,
        )
        if not ok:
            break
        page.wait_for_timeout(900)

    (OUT / f"questions_{EXAM_TEST_ID}.json").write_text(
        json.dumps(questions, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT / f"page_{EXAM_TEST_ID}.html").write_text(page.content(), encoding="utf-8")
    print(f"\n共捕获 {len(questions)} 道题, 已存 {OUT}")
    ctx.close()
    b.close()
