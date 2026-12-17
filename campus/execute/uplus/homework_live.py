#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""U+ 作业抓题 worker (只读, 不代写, 不提交).

流程:
    通过 U+ API 读取作业详情与题目 -> 保存题目 JSON / Markdown 到 run_dir
    -> 写入 task_<id>.json 状态, 供通用调度器与 status 查询.

规则:
    不向平台写入任何答案, 不上传附件, 不点击提交;
    已有草稿仅记录到产物中供人工查看.
"""

from __future__ import annotations

import argparse
import html
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass

from campus.adapters.uplus import homework as up
from campus.solve.cache import atomic_write_json


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def log(task_id: str, message: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] [uplus {task_id}] {message}", flush=True)


def state_path(run_dir: Path, task_id: str) -> Path:
    return run_dir / f"task_{task_id}.json"


def update_state(run_dir: Path, tid: str, **fields: Any) -> None:
    path = state_path(run_dir, tid)
    data: dict[str, Any] = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data.update(fields)
    data["updated_at"] = now_iso()
    atomic_write_json(path, data)


def html_to_text(value: Any) -> str:
    text = str(value or "")
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</p\s*>", "\n", text)
    text = re.sub(r"(?i)</li\s*>", "\n", text)
    text = re.sub(r"<[^>]+>", "", text)
    text = html.unescape(text)
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def draft_marker(detail: dict[str, Any]) -> str:
    answer = detail.get("userAnswer")
    att = detail.get("attachmentStu") or {}
    if isinstance(att, dict) and att.get("url"):
        return f"已有附件草稿: {att.get('originFileName') or att.get('name') or ''}"
    if answer and str(answer).strip() not in ("附件提交类型", "None", "null"):
        return "已有文本草稿"
    return ""


def collect_task(
    task_id: str,
    title: str,
    course_id: str,
    homework_id: str,
    run_dir: Path,
) -> dict[str, Any]:
    started = now_iso()
    update_state(
        run_dir,
        task_id,
        status="starting",
        stage="collecting",
        mode="collect_only",
        submitted=False,
        task_id=task_id,
        title=title,
        course_id=course_id,
        started_at=started,
    )

    detail = up.published_detail(task_id) if task_id else {}
    if not homework_id:
        homework_id = str(detail.get("homeworkId") or "")
    q_list = up.homework_questions(homework_id) if homework_id else []
    questions: list[dict[str, Any]] = []
    for index, item in enumerate(q_list, start=1):
        qid = str(item.get("id") or "")
        qdetail = up.question_detail(qid) if qid else {}
        questions.append(
            {
                "index": index,
                "question_id": qid,
                "type": qdetail.get("qsnType") or item.get("qsnType"),
                "score": qdetail.get("everyScore") or item.get("everyScore"),
                "title_html": qdetail.get("titleText") or "",
                "title": html_to_text(qdetail.get("titleText")),
                "user_answer_html": qdetail.get("userAnswer") or "",
                "user_answer": html_to_text(qdetail.get("userAnswer")),
                "attachment": qdetail.get("attachmentStu") or None,
                "draft": draft_marker(qdetail),
            }
        )

    payload = {
        "platform": "uplus",
        "mode": "collect_only",
        "submitted": False,
        "published_id": task_id,
        "homework_id": homework_id,
        "course_id": course_id,
        "title": title,
        "collected_at": now_iso(),
        "detail": {
            k: detail.get(k)
            for k in (
                "id",
                "homeworkId",
                "submitTask",
                "reviewTask",
                "aiReviewStatus",
                "readType",
                "showAnswer",
                "showScore",
                "endTime",
                "delaySubmit",
                "homeworkDTO",
            )
            if k in detail
        },
        "questions": questions,
    }
    json_path = run_dir / f"task_{task_id}.raw.json"
    md_path = run_dir / f"task_{task_id}.md"
    payload["questions"] = [
        {k: v for k, v in q.items() if k not in ("title_html", "user_answer_html")}
        for q in questions
    ]
    atomic_write_json(json_path, payload)

    lines = [
        f"# {title}",
        "",
        f"- 平台: U+",
        f"- 模式: 仅抓题 (collect_only), 未修改平台内容, 未提交",
        f"- course_id: {course_id}",
        f"- published_id: {task_id}",
        f"- homework_id: {homework_id}",
        f"- 抓取时间: {payload['collected_at']}",
        f"- 题目数: {len(questions)}",
        "",
    ]
    for q in questions:
        lines.append(f"## 第 {q['index']} 题 ({q['score']} 分)")
        lines.append("")
        lines.append(q["title"] or "(无题干)")
        lines.append("")
        if q["draft"]:
            lines.append(f"- 状态: {q['draft']}")
            if q["attachment"] and isinstance(q["attachment"], dict):
                lines.append(f"- 附件: {q['attachment'].get('originFileName') or q['attachment'].get('name')}")
            if q["user_answer"]:
                lines.append("")
                lines.append("已保存草稿:")
                lines.append("")
                lines.append(q["user_answer"])
            lines.append("")
    md_path.write_text("\n".join(lines).rstrip() + "\n", encoding="utf-8")

    finished = now_iso()
    result = {
        "status": "done",
        "stage": "collected",
        "mode": "collect_only",
        "submitted": False,
        "question_count": len(questions),
        "draft_count": sum(1 for q in questions if q["draft"]),
        "artifact": str(md_path),
        "raw_json": str(json_path),
        "finished_at": finished,
        "error": "",
    }
    update_state(run_dir, task_id, **result)
    log(task_id, f"抓题完成: {len(questions)} 题, 产物={md_path.name} (未提交)")
    return result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="U+ 作业只读抓题 worker")
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--title", default="")
    parser.add_argument("--url", default="")
    parser.add_argument("--course-id", default="")
    parser.add_argument("--homework-id", default="")
    parser.add_argument("--run-dir", required=True)
    args = parser.parse_args(argv)

    run_dir = Path(args.run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    task_id = str(args.task_id)
    course_id = str(args.course_id or "")
    if not course_id and args.url:
        m = re.search(r"/course/workAnswer/([0-9a-fA-F]+)/", args.url)
        if m:
            course_id = m.group(1)
    t0 = time.time()
    try:
        collect_task(task_id, args.title, course_id, args.homework_id, run_dir)
    except up.NeedsLogin as exc:
        update_state(
            run_dir,
            task_id,
            status="failed",
            stage="collecting",
            mode="collect_only",
            submitted=False,
            finished_at=now_iso(),
            error=f"登录态错误: {exc}",
        )
        log(task_id, f"登录态错误: {exc}")
        return 2
    except Exception as exc:
        update_state(
            run_dir,
            task_id,
            status="failed",
            stage="collecting",
            mode="collect_only",
            submitted=False,
            finished_at=now_iso(),
            error=f"{type(exc).__name__}: {exc}",
        )
        log(task_id, f"抓题失败: {type(exc).__name__}: {exc}")
        return 1
    log(task_id, f"耗时 {time.time() - t0:.2f}s")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
