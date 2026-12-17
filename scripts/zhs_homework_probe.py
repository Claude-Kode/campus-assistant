"""点击智慧树课程「任务·作业·考试」, 完整录下 taskList 的请求与响应.

用法:
    uv run python scripts/zhs_homework_probe.py
"""

from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".auth" / "zhihuishu" / "state.json"
OUT = ROOT / "data" / "raw" / "zhihuishu" / "homework_probe"
OUT.mkdir(parents=True, exist_ok=True)

COURSE = "https://ai-smart-course-student-pro.zhihuishu.com/singleCourse/knowledgeStudy/2083547319324798976/240167"

captured: list[dict] = []


def on_response(resp) -> None:
    url = resp.url
    if "taskList" not in url and "task-type" not in url:
        return
    req = resp.request
    try:
        body = resp.text()
    except Exception:
        body = ""
    captured.append(
        {
            "url": url,
            "method": req.method,
            "post_data": req.post_data,
            "req_headers": dict(req.headers),
            "status": resp.status,
            "body": body,
        }
    )
    print(f"{req.method} {resp.status}  {len(body):>8}B  {url}")


with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True)
    ctx = browser.new_context(storage_state=str(STATE))
    page = ctx.new_page()
    page.on("response", on_response)
    page.goto(COURSE, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(7000)

    page.evaluate(
        """
        () => {
          const els = [...document.querySelectorAll('div,span,a,li')].filter(el => {
            const t = (el.innerText || '').trim();
            const r = el.getBoundingClientRect();
            return t === '任务·作业·考试' && r.width > 0 && r.height > 0;
          });
          if (els.length) els[0].click();
        }
        """
    )
    page.wait_for_timeout(10000)

    (OUT / "tasklist_full.json").write_text(json.dumps(captured, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n已存: {OUT / 'tasklist_full.json'}")
    ctx.close()
    browser.close()
