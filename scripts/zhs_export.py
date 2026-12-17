"""把已抓到的智慧树概率论题目导出为可读 HTML, 并生成 49 个作业的清单.

用法:
    uv run python scripts/zhs_export.py
"""

from __future__ import annotations

import csv
import hashlib
import html
import json
import re
from pathlib import Path

import httpx

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "out" / "zhihuishu-probability"

END_TIMES = {
    822995: "2026-11-08 22:00:00",
    763278: "2026-10-11 22:00:00",
    763276: "2026-10-11 22:00:00",
    763271: "2026-10-11 22:00:00",
    763268: "2026-10-11 22:00:00",
    772573: "2026-10-04 22:00:00",
    763254: "2026-10-04 22:00:00",
    729696: "2026-10-04 22:00:00",
    772557: "2026-09-27 22:00:00",
    707313: "2026-09-12 22:00:00",
}

CSS = """
body { font-family: -apple-system, "Segoe UI", "Microsoft YaHei", sans-serif;
       max-width: 920px; margin: 0 auto; padding: 24px 32px; color: #1f2329; line-height: 1.8; }
h1 { font-size: 24px; border-bottom: 2px solid #604FFD; padding-bottom: 8px; }
h2 { font-size: 19px; margin-top: 40px; color: #2b2f36; border-left: 4px solid #604FFD; padding-left: 10px; }
.meta { color: #6b7280; font-size: 13px; margin-bottom: 8px; }
.q { border: 1px solid #e5e7eb; border-radius: 10px; padding: 16px 18px; margin: 16px 0; background: #fff; }
.q-head { font-weight: 600; margin-bottom: 8px; }
.q-type { color: #604FFD; font-size: 12px; margin-left: 6px; }
.content img, .option img, .analysis img { max-width: 100%; vertical-align: middle; }
.options { margin: 10px 0 0 0; padding-left: 0; list-style: none; }
.options li { padding: 6px 10px; border-radius: 6px; margin: 5px 0; background: #f7f8fa; }
.options li.correct { background: #e8f7ee; }
.tag { font-size: 12px; padding: 1px 7px; border-radius: 4px; margin-left: 8px; }
.ok { background: #d1fae5; color: #065f46; }
.bad { background: #fee2e2; color: #991b1b; }
.answer { margin-top: 10px; font-size: 14px; color: #374151; }
.analysis { margin-top: 8px; font-size: 14px; color: #4b5563; border-top: 1px dashed #e5e7eb; padding-top: 8px; }
"""


def strip_tags(text: str) -> str:
    text = re.sub(r"<[^>]+>", "", text or "")
    return re.sub(r"\s+", " ", text).strip()


def render_html(results: list[dict]) -> str:
    parts = [
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>",
        "<title>概率论与数理统计 - 已完成作业题目</title>",
        f"<style>{CSS}</style></head><body>",
        "<h1>概率论与数理统计 (王玲) - 已完成作业题目</h1>",
        "<p class='meta'>来源: 智慧树 AI 智慧课程 | 共 10 份已完成作业 / 52 道题 | "
        "公式以图片形式保留, 需联网加载</p>",
    ]
    for r in results:
        parts.append(f"<h2>{html.escape(r['title'])}</h2>")
        parts.append(
            f"<div class='meta'>得分 {r['score']} / {r.get('total_score') or '?'} | "
            f"截止 {r['end_time'] or '?'} | 共 {len(r['questions'])} 题</div>"
        )
        for idx, q in enumerate(r["questions"], 1):
            qtype = html.escape(q.get("questionTypeName") or "")
            parts.append("<div class='q'>")
            parts.append(f"<div class='q-head'>{idx}.{f' <span class=q-type>{qtype}</span>' if qtype else ''}</div>")
            parts.append(f"<div class='content'>{q.get('content') or ''}</div>")

            opts = q.get("optionVos") or []
            if opts:
                parts.append("<ul class='options'>")
                for o in opts:
                    label = "ABCDEFGH"[o.get("sort", 1) - 1] if o.get("sort") else "?"
                    cls = "correct" if o.get("isCorrect") else ""
                    tail = " <span class='tag ok'>正确答案</span>" if o.get("isCorrect") else ""
                    parts.append(f"<li class='{cls}'><b>{label}.</b> {o.get('content') or ''}{tail}</li>")
                parts.append("</ul>")

            ua = (q.get("userAnswerVo") or [{}])[0]
            answer = ua.get("answer")
            if answer:
                if str(answer).isdigit() and opts:
                    match = next((o for o in opts if o.get("id") == int(answer)), None)
                    if match:
                        label = "ABCDEFGH"[match.get("sort", 1) - 1]
                        parts.append(f"<div class='answer'>你的作答: <b>{label}</b>")
                    else:
                        parts.append(f"<div class='answer'>你的作答: {html.escape(str(answer))}")
                else:
                    parts.append(f"<div class='answer'>你的作答: {answer}")
                if ua.get("isCorrect") is not None:
                    ok = ua.get("isCorrect") == 1
                    parts.append(
                        f" <span class='tag {'ok' if ok else 'bad'}'>{'正确' if ok else '错误'}</span>"
                    )
                if ua.get("score") is not None:
                    parts.append(f" 得分 {ua['score']}")
                parts.append("</div>")

            analysis = q.get("analysisVo") or {}
            body = analysis.get("analyze") or analysis.get("content")
            if body:
                parts.append(f"<div class='analysis'><b>解析:</b> {body}</div>")
            parts.append("</div>")
    parts.append("</body></html>")
    return "\n".join(parts)


def localize_images(text: str, cache: dict[str, str], client: httpx.Client) -> str:
    """把 <img src="http..."> 换成本地 assets/ 路径."""
    urls = re.findall(r'<img[^>]+src="(https?://[^"]+)"', text or "")
    for url in urls:
        if url in cache:
            continue
        ext = ".png"
        m = re.search(r"\.(png|jpg|jpeg|gif|webp)(?:\?|$)", url, re.I)
        if m:
            ext = "." + m.group(1).lower()
        name = hashlib.sha1(url.encode()).hexdigest()[:16] + ext
        target = OUT / "assets" / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            try:
                resp = client.get(url, timeout=30.0)
                resp.raise_for_status()
                target.write_bytes(resp.content)
            except Exception as exc:
                print("图片下载失败:", url[:80], type(exc).__name__)
                cache[url] = url
                continue
        cache[url] = f"assets/{name}"
    for url, local in cache.items():
        text = text.replace(f'src="{url}"', f'src="{local}"')
    return text


def load_tasks() -> list[dict]:
    tasks: dict[int, dict] = {}

    full = ROOT / "data" / "raw" / "zhihuishu" / "homework_probe" / "tasklist_full.json"
    if full.exists():
        for item in json.loads(full.read_text(encoding="utf-8")):
            if item["url"].endswith("/task/taskList"):
                for t in json.loads(item["body"])["data"]:
                    tasks[t["id"]] = t

    done = ROOT / "data" / "raw" / "zhihuishu" / "done_detail" / "captured.json"
    if done.exists():
        for item in json.loads(done.read_text(encoding="utf-8")):
            if item["url"].endswith("/task/taskList"):
                for t in json.loads(item["body"])["data"]:
                    tasks[t["id"]] = t
    return sorted(tasks.values(), key=lambda t: (t.get("endTime") or "", t.get("taskName") or ""))


def write_task_list(tasks: list[dict]) -> None:
    csv_path = OUT / "tasks.csv"
    with csv_path.open("w", encoding="utf-8-sig", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerow(["状态", "截止时间", "作业名称", "得分", "题数", "taskId", "examTestId"])
        for t in tasks:
            writer.writerow([
                "已完成" if t.get("examStatus") == 6 else "未完成",
                t.get("endTime") or "",
                t.get("taskName") or "",
                t.get("score") if t.get("score") is not None else "",
                t.get("questionNum") or "",
                t.get("id"),
                t.get("examTestId"),
            ])

    pending = [t for t in tasks if t.get("examStatus") != 6]
    now = "2026-12-01 00:00:00"
    upcoming = [t for t in pending if (t.get("endTime") or "") >= now]
    md = ["# 概率论与数理统计 - 作业清单", "",
          f"共 {len(tasks)} 个任务, 未完成 {len(pending)} 个, 其中未到期 {len(upcoming)} 个", "",
          "## 接下来到期", "",
          "| 截止时间 | 作业 | taskId |", "|---|---|---|"]
    for t in upcoming:
        md.append(f"| {t.get('endTime') or ''} | {t.get('taskName') or ''} | {t.get('id')} |")

    md += ["", "## 未完成 (全部, 含已过期)", "",
           "| 截止时间 | 作业 | taskId |", "|---|---|---|"]
    for t in pending:
        md.append(f"| {t.get('endTime') or ''} | {t.get('taskName') or ''} | {t.get('id')} |")

    md += ["", "## 已完成", "", "| 截止时间 | 作业 | 得分 |", "|---|---|---|"]
    for t in tasks:
        if t.get("examStatus") != 6:
            continue
        score = t.get("score")
        md.append(f"| {t.get('endTime') or ''} | {t.get('taskName') or ''} | {score if score is not None else ''} |")
    (OUT / "tasks.md").write_text("\n".join(md), encoding="utf-8")


def main() -> None:
    results = json.loads((OUT / "questions.json").read_text(encoding="utf-8"))
    for r in results:
        r["end_time"] = END_TIMES.get(r["task_id"], "")

    pending_file = OUT / "pending_903250.json"
    if pending_file.exists():
        results.append(
            {
                "task_id": 903250,
                "exam_test_id": 4575592,
                "title": "7.1 假设检验 (未提交, 仅题目)",
                "score": "未提交",
                "total_score": 75.0,
                "end_time": "2026-12-04 22:00:00",
                "questions": json.loads(pending_file.read_text(encoding="utf-8")),
            }
        )

    (OUT / "questions.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")

    page_html = render_html(results)
    cache: dict[str, str] = {}
    with httpx.Client(
        headers={"User-Agent": "Mozilla/5.0", "Referer": "https://ai-smart-course-student-pro.zhihuishu.com/"},
        follow_redirects=True,
    ) as client:
        page_html = localize_images(page_html, cache, client)
    (OUT / "index.html").write_text(page_html, encoding="utf-8")

    write_task_list(load_tasks())
    print(f"图片: {len(set(cache.values()))} 张本地化")
    print(f"HTML: {OUT / 'index.html'}")
    print(f"清单: {OUT / 'tasks.md'}, {OUT / 'tasks.csv'}")


if __name__ == "__main__":
    main()
