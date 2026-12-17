"""批量抓取智慧树已完成作业的题目 (题干/选项/答案/得分).

流程: testDetail 结果页 -> 查看解析 -> examloop 答题页 -> 逐题点击 -> 拦截 getExamQuestionInfo.

用法:
    uv run python scripts/zhs_scrape_completed.py
"""

from __future__ import annotations

import html
import json
import re
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
STATE = ROOT / ".auth" / "zhihuishu" / "state.json"
OUT = ROOT / "data" / "out" / "zhihuishu-probability"
OUT.mkdir(parents=True, exist_ok=True)

COURSE_ID = "2083547319324798976"
CLASS_ID = "240167"

# 已完成作业 (taskId, examTestId, 标题, 得分, 满分)
TASKS = [
    (822995, 4309332, "3.5 二维随机变量函数的分布", 30.0, 40.0),
    (763278, 3982795, "2.4 随机变量函数的分布", 35.0, 45.0),
    (763276, 3982792, "2.3 连续型随机变量", 45.0, None),
    (763271, 3982784, "2.2 离散型随机变量", 45.0, None),
    (763268, 3982777, "2.1 随机变量与分布函数", 20.0, None),
    (772573, 4023121, "试卷任务 09-22 二项分布与泊松分布", 10.0, None),
    (763254, 3982687, "课堂练习-互评-2.3连续型随机变量及其分布", 10.8, None),
    (729696, 3800198, "课堂练习-互评-2.2分布函数与分布律", 8.1, None),
    (772557, 4023082, "试卷任务 09-22 16:37", 10.0, None),
    (707313, 3687487, "课堂练习-互评-1.3全概率贝叶斯", 10.8, None),
]

current: list[dict] = []


def on_response(resp) -> None:
    if "getExamQuestionInfo" not in resp.url:
        return
    try:
        payload = resp.json()
    except Exception:
        return
    data = payload.get("data") or {}
    if data.get("id"):
        current.append(data)


def scrape_task(ctx, task_id: int, exam_test_id: int) -> tuple[list[dict], str]:
    """返回 (题目列表, 题目总数文本)."""
    global current
    current = []

    page = ctx.new_page()
    page.on("response", on_response)
    url = (
        f"https://ai-smart-course-student-pro.zhihuishu.com/testDetail/{COURSE_ID}/{CLASS_ID}/"
        f"{exam_test_id}/0/{task_id}?examType=0&currentLabel=1"
    )
    page.goto(url, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(6000)

    text = page.inner_text("body")
    m = re.search(r"(\d+)\s*道题", text)
    total = int(m.group(1)) if m else 0

    clicked = page.evaluate(
        """() => {
          const btns = [...document.querySelectorAll('.info-btn')].filter(e => (e.innerText||'').includes('查看'));
          if (!btns.length) return false;
          btns[0].click();
          return true;
        }"""
    )
    if not clicked:
        page.close()
        return [], f"没有查看解析按钮 (题数 {total})"

    page.wait_for_timeout(6000)
    if "examloop.zhihuishu.com" not in page.url:
        page.wait_for_timeout(6000)

    for i in range(1, max(total, 1) + 1):
        page.evaluate(
            """(i) => {
              const btns = [...document.querySelectorAll('button')].filter(el => {
                const t = (el.innerText || '').trim();
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0 && t === String(i);
              });
              if (btns.length) btns[btns.length - 1].click();
            }""",
            i,
        )
        page.wait_for_timeout(700)

    # 去重并按首次出现顺序
    seen: set[int] = set()
    unique: list[dict] = []
    for q in current:
        if q["id"] in seen:
            continue
        seen.add(q["id"])
        unique.append(q)

    page.close()
    return unique, f"题数 {total}, 抓到 {len(unique)}"


def render_html(results: list[dict]) -> str:
    css = """
    body { font-family: -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif;
           max-width: 900px; margin: 0 auto; padding: 24px 32px; color: #1f2329; line-height: 1.75; }
    h1 { font-size: 24px; border-bottom: 2px solid #604FFD; padding-bottom: 8px; }
    h2 { font-size: 19px; margin-top: 36px; color: #2b2f36; }
    .meta { color: #6b7280; font-size: 13px; margin-bottom: 6px; }
    .q { border: 1px solid #e5e7eb; border-radius: 10px; padding: 16px 18px; margin: 16px 0; }
    .q-head { font-weight: 600; margin-bottom: 8px; }
    .q-type { color: #604FFD; font-size: 12px; margin-left: 6px; }
    .content img, .option img { max-width: 100%; vertical-align: middle; }
    .options { margin: 10px 0 0 0; padding-left: 0; list-style: none; }
    .options li { padding: 6px 10px; border-radius: 6px; margin: 4px 0; background: #f7f8fa; }
    .options li.correct { background: #e8f7ee; }
    .tag { font-size: 12px; padding: 1px 7px; border-radius: 4px; margin-left: 8px; }
    .ok { background: #d1fae5; color: #065f46; }
    .bad { background: #fee2e2; color: #991b1b; }
    .answer { margin-top: 10px; font-size: 14px; color: #374151; }
    .analysis { margin-top: 6px; font-size: 14px; color: #4b5563; }
    """
    parts = [
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>",
        f"<title>智慧树 概率论与数理统计 已完成作业题目</title><style>{css}</style></head><body>",
        "<h1>概率论与数理统计 (王玲) — 已完成作业题目</h1>",
        "<p class='meta'>来源: 智慧树 AI 智慧课程 · 仅包含已完成的 10 份作业 · "
        "公式以图片形式保留, 需联网加载</p>",
    ]
    for r in results:
        parts.append(f"<h2>{html.escape(r['title'])}</h2>")
        parts.append(
            f"<div class='meta'>得分 {r['score']} / {r.get('total_score') or '?'} · "
            f"截止 {r['end_time']} · 共 {len(r['questions'])} 题</div>"
        )
        for idx, q in enumerate(r["questions"], 1):
            qtype = html.escape(q.get("questionTypeName") or "")
            parts.append("<div class='q'>")
            parts.append(
                f"<div class='q-head'>{idx}. <span class='q-type'>{qtype}</span></div>"
            )
            parts.append(f"<div class='content'>{q.get('content') or ''}</div>")
            opts = q.get("optionVos") or []
            if opts:
                parts.append("<ul class='options'>")
                for o in opts:
                    cls = "correct" if o.get("isCorrect") else ""
                    label = "ABCDEFGH"[o.get("sort", 1) - 1] if o.get("sort") else "?"
                    parts.append(
                        f"<li class='{cls}'><b>{label}.</b> {o.get('content') or ''}"
                        f"{' <span class=\"tag ok\">正确答案</span>' if o.get('isCorrect') else ''}</li>"
                    )
                parts.append("</ul>")
            ua = (q.get("userAnswerVo") or [{}])[0]
            status = "正确" if ua.get("isCorrect") == 1 else ("错误" if ua.get("isCorrect") == 0 else "")
            if status:
                cls = "ok" if status == "正确" else "bad"
                parts.append(f"<div class='answer'>你的作答: <span class='tag {cls}'>{status}</span> "
                             f"得分 {ua.get('score', 0)}</div>")
            analysis = q.get("analysisVo") or {}
            if analysis.get("content"):
                parts.append(f"<div class='analysis'>解析: {analysis['content']}</div>")
            parts.append("</div>")
    parts.append("</body></html>")
    return "\n".join(parts)


def main() -> None:
    results = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        ctx = browser.new_context(storage_state=str(STATE))

        for task_id, exam_test_id, title, score, total_score in TASKS:
            print(f"\n=== {title} (task={task_id}, examTest={exam_test_id}) ===")
            try:
                questions, note = scrape_task(ctx, task_id, exam_test_id)
            except Exception as exc:
                print("失败:", type(exc).__name__, exc)
                continue
            print(note)
            results.append(
                {
                    "task_id": task_id,
                    "exam_test_id": exam_test_id,
                    "title": title,
                    "score": score,
                    "total_score": total_score,
                    "end_time": "",
                    "questions": questions,
                }
            )
            # 每份作业单独存
            (OUT / f"{task_id}.json").write_text(
                json.dumps(questions, ensure_ascii=False, indent=2), encoding="utf-8"
            )

        ctx.close()
        browser.close()

    (OUT / "questions.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    (OUT / "index.html").write_text(render_html(results), encoding="utf-8")
    total_q = sum(len(r["questions"]) for r in results)
    print(f"\n共 {len(results)} 份作业 / {total_q} 道题")
    print(f"输出: {OUT}")


if __name__ == "__main__":
    main()
