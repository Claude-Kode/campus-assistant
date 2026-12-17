#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""智慧树考试批量答题脚本 (单页面连续完成多题, 支持选择题和文本题).

流程:
    打开考试页 -> 读取统一答案计划 -> 逐题切换 -> 选择题点击或文本题填充
    -> 触发保存并校验 -> 记录断点 -> 点击下一题/提交.
    支持旧版仅含 aiLetters 的答案 JSON, 也支持统一 answer_plan 格式.

用法:
    python -m campus.execute.zhihuishu.exam_batch
    python -m campus.execute.zhihuishu.exam_batch --answers answer_plan.json --max 20
    python -m campus.execute.zhihuishu.exam_batch --headed --keep-open 5
    python -m campus.execute.zhihuishu.exam_batch --fresh   # 忽略已有断点文件
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright

from campus.config import DATA_DIR
from campus.solve.plain_text import markdown_to_plain  # noqa: E402
from campus.execute.zhihuishu.exam_control import (  # noqa: E402
    DEFAULT_URL,
    STATE,
    click_next_or_submit,
    fill_text_answer,
    get_current_question_text,
    get_selected_letters,
    get_text_fill_state,
    goto_question,
    select_option,
    wait_exam_ready,
    wait_for_save_result,
    wait_for_text_inputs,
    wait_selected,
)

DEFAULT_ANSWERS = DATA_DIR / "out" / "answer_plan.json"
DEFAULT_CHECKPOINT_DIR = DATA_DIR / "checkpoints"


def _as_str_list(value: Any) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        return [value] if value.strip() else []
    if isinstance(value, (list, tuple)):
        return [str(x) for x in value if x is not None]
    return [str(value)]


def _normalize_plan_entry(entry: dict[str, Any], idx: int | None = None) -> dict[str, Any] | None:
    """把多种答案 JSON 写法统一为内部执行计划项."""
    index = entry.get("index", idx)
    if index is None:
        return None
    try:
        index = int(index)
    except (TypeError, ValueError):
        return None

    kind = str(entry.get("kind") or "").strip()
    letters_raw = entry.get("letters")
    if letters_raw is None:
        letters_raw = entry.get("aiLetters")
    if letters_raw is None:
        letters_raw = entry.get("answerLetters")
    letters = ""
    if isinstance(letters_raw, str):
        letters = re.sub(r"[^A-Za-z]", "", letters_raw).upper()
    elif isinstance(letters_raw, (list, tuple)):
        letters = "".join(re.sub(r"[^A-Za-z]", "", str(x)).upper() for x in letters_raw)
    letters = "".join(dict.fromkeys(letters))

    values_raw = entry.get("text_values")
    if values_raw is None:
        values_raw = entry.get("aiValues")
    if values_raw is None:
        values_raw = entry.get("values")
    if values_raw is None:
        values_raw = entry.get("answers")
    values = _as_str_list(values_raw)

    if letters:
        if not kind:
            kind = "multiple" if len(letters) > 1 else "single"
        mode = "choice"
    elif values:
        if not kind:
            kind = "fill" if len(values) > 1 else "essay"
        mode = "text"
        # 智慧树文本工作台不渲染 Markdown, 文本答案统一转为纯文本
        values = [markdown_to_plain(v) for v in values]
    else:
        return None

    return {
        "index": index,
        "questionId": entry.get("questionId"),
        "type": entry.get("type") or entry.get("questionTypeName") or kind,
        "kind": kind,
        "mode": mode,
        "letters": letters,
        "values": values,
    }


def load_plan(path: Path) -> dict[int, dict[str, Any]]:
    """读取答案计划, 兼容旧版 AI答案 JSON 和统一 plan 格式."""
    data = json.loads(path.read_text(encoding="utf-8"))
    raw_items: list[dict[str, Any]] = []
    if isinstance(data, dict):
        for key in ("results", "questions", "items", "plan"):
            value = data.get(key)
            if isinstance(value, list):
                raw_items = [x for x in value if isinstance(x, dict)]
                break
        if not raw_items and isinstance(data.get("answers"), dict):
            raw_items = [
                {"index": int(k), **(v if isinstance(v, dict) else {"values": v})}
                for k, v in data["answers"].items()
                if str(k).isdigit()
            ]
    elif isinstance(data, list):
        raw_items = [x for x in data if isinstance(x, dict)]

    result: dict[int, dict[str, Any]] = {}
    for pos, item in enumerate(raw_items, 1):
        normalized = _normalize_plan_entry(item, pos)
        if normalized:
            result[normalized["index"]] = normalized
    return result


def checkpoint_path_for(url: str, checkpoint_dir: Path) -> Path:
    query = parse_qs(urlparse(url).query)
    paper_id = (query.get("examPaperId") or [None])[0]
    if paper_id and re.fullmatch(r"[A-Za-z0-9_-]+", str(paper_id)):
        name = f"zhs_exam_{paper_id}.json"
    else:
        name = f"zhs_exam_{hashlib.sha256(url.encode('utf-8')).hexdigest()[:16]}.json"
    return checkpoint_dir / name


def load_checkpoint(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def save_checkpoint(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    data["updated_at"] = datetime.now().isoformat(timespec="seconds")
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)


def trigger_save(page, question_idx: int, save_results: list[tuple[bool, str]], retries: int = 1) -> tuple[bool, bool, str]:
    """点击当前题号触发 saveBatchAnswer, 失败时仅重试保存, 不重新调用 AI."""
    got = False
    ok = False
    detail = ""
    for attempt in range(retries + 1):
        before_count = len(save_results)
        if not goto_question(page, question_idx):
            got, ok, detail = False, False, "找不到当前题号按钮"
        else:
            got, ok, detail = wait_for_save_result(page, save_results, before_count, timeout_s=5.0)
        if got and ok:
            return got, ok, detail
        if attempt < retries:
            page.wait_for_timeout(300)
    return got, ok, detail


def _compact_text(text: str) -> str:
    return re.sub(r"\s+", "", text or "")


def text_state_contains(state: dict[str, Any], values: list[str]) -> bool:
    actual_values = [str(x) for x in (state.get("plainInputs") or [])] + [
        str(x) for x in (state.get("editors") or [])
    ]
    combined = _compact_text("\n".join(actual_values))
    if not combined:
        return False
    expected = [_compact_text(v) for v in values if _compact_text(v)]
    if not expected:
        return False
    return all(part in combined for part in expected)


def main() -> int:
    parser = argparse.ArgumentParser(description="智慧树考试单页面批量答题")
    parser.add_argument("--url", default=DEFAULT_URL)
    parser.add_argument("--max", type=int, default=11, help="最多尝试完成多少题, 默认 11")
    parser.add_argument("--answers", "--plan", dest="answers", default=str(DEFAULT_ANSWERS), help="答案 JSON 路径, 支持旧版答案缓存或统一 plan")
    parser.add_argument("--checkpoint-dir", default=str(DEFAULT_CHECKPOINT_DIR), help="断点目录")
    parser.add_argument("--fresh", action="store_true", help="忽略已有断点并从当前状态执行")
    parser.add_argument("--headed", action="store_true")
    parser.add_argument("--keep-open", type=float, default=0)
    parser.add_argument("--state", default=str(STATE))
    args = parser.parse_args()
    if not args.url:
        print("错误: 请通过 --url 指定考试页地址")
        return 2

    plan = load_plan(Path(args.answers))
    if not plan:
        print("错误: 答案计划为空")
        return 2

    ckpt_path = checkpoint_path_for(args.url, Path(args.checkpoint_dir))
    checkpoint = {} if args.fresh else load_checkpoint(ckpt_path)
    if checkpoint.get("submitted"):
        print(f"[断点] {ckpt_path} 已记录该试卷已提交, 跳过执行; 如需强制重跑请加 --fresh")
        return 0
    completed_map: dict[str, Any] = checkpoint.get("completed") or {}
    if completed_map:
        print(f"[断点] 已加载 {ckpt_path}, 已完成题号: {sorted(int(k) for k in completed_map)}", flush=True)

    def mark_completed(question_idx: int, summary: str) -> None:
        completed_map[str(question_idx)] = {
            "completed_at": datetime.now().isoformat(timespec="seconds"),
            "summary": summary,
        }
        checkpoint.update({"url": args.url, "completed": completed_map, "total": sheet.get("total")})
        save_checkpoint(ckpt_path, checkpoint)

    sheet: dict[str, Any] = {"total": None}
    save_results: list[tuple[bool, str]] = []
    start_all = time.time()

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not args.headed)
        context = browser.new_context(
            storage_state=args.state,
            viewport={"width": 1440, "height": 900},
            locale="zh-CN",
        )
        page = context.new_page()
        page.on("dialog", lambda dialog: dialog.accept())

        def on_response(resp):
            url = resp.url
            if "getAnswerSheetInformation" in url:
                try:
                    payload = resp.json()
                    parts = payload.get("data", {}).get("partSheetVos", [])
                    sheet["total"] = sum(len(p.get("questionSheetVos") or []) for p in parts)
                except Exception:
                    pass
            if "saveBatchAnswer" in url:
                ok = False
                detail = ""
                try:
                    payload = resp.json()
                    detail = json.dumps(payload, ensure_ascii=False)[:160]
                    ok = resp.status == 200 and payload.get("code") == 0 and payload.get("data") is True
                except Exception as exc:
                    detail = f"解析失败: {exc}"
                save_results.append((ok, detail))

        page.on("response", on_response)
        print(f"[打开] {args.url}", flush=True)
        page.goto(args.url, wait_until="domcontentloaded", timeout=60000)
        wait_exam_ready(page)
        page.wait_for_timeout(500)
        total = sheet["total"]
        if not total:
            total = page.evaluate(
                """() => {
                  const nums = new Set();
                  for (const el of document.querySelectorAll('*')) {
                    const t = (el.innerText || '').trim();
                    if (!/^\\d{1,2}$/.test(t) || el.children.length !== 0) continue;
                    const r = el.getBoundingClientRect();
                    if (r.width >= 20 && r.width <= 44 && r.height >= 20 && r.height <= 44 && r.x > 0 && r.y > 0) nums.add(Number(t));
                  }
                  return Math.max(0, ...nums);
                }"""
            )
        print(f"[信息] 试卷题目总数={total}, 计划包含题号={sorted(plan)}", flush=True)
        if args.max > total:
            print(f"[提示] 请求最多完成 {args.max} 题, 但当前试卷只有 {total} 题, 将完成前 {total} 题后在最后一题停止", flush=True)

        planned = min(args.max, total)
        current_idx = 0
        completed = 0
        rows: list[str] = []

        for idx in range(1, planned + 1):
            item = plan.get(idx)
            if not item:
                print(f"[跳过] 第 {idx} 题没有答案计划", flush=True)
                break
            if str(idx) in completed_map:
                print(f"[断点] 第 {idx} 题已完成, 跳过", flush=True)
                completed += 1
                rows.append(f"Q{idx:02d} skipped_by_checkpoint mode={item.get('mode')}")
                continue

            t_q = time.time()
            if current_idx != idx:
                if not goto_question(page, idx):
                    print(f"[失败] 第 {idx} 题无法切换到题号", flush=True)
                    break
                current_idx = idx
            mode = item["mode"]
            save_ok = True
            save_ms = 0.0
            action = ""

            if mode == "choice":
                letters = item["letters"]
                before = get_selected_letters(page)
                need_click = [ch for ch in letters if ch not in before]
                if not need_click:
                    action = f"already {letters}"
                    print(f"[第 {idx} 题] 已是 {letters}, 跳过点击", flush=True)
                    save_ok = True
                else:
                    t_click = time.time()
                    for ch in need_click:
                        if not select_option(page, ch):
                            print(f"[失败] 第 {idx} 题找不到选项 {ch}", flush=True)
                            action = f"missing option {ch}"
                            save_ok = False
                            break
                    if not save_ok:
                        break
                    for ch in letters:
                        if not wait_selected(page, ch):
                            print(f"[失败] 第 {idx} 题点击后未检测到 {ch} 被选中", flush=True)
                            save_ok = False
                            break
                    if not save_ok:
                        break
                    click_ms = (time.time() - t_click) * 1000
                    action = f"click {letters} ({click_ms:.0f}ms)"
                    t_save = time.time()
                    got, saved, detail = trigger_save(page, idx, save_results)
                    save_ms = (time.time() - t_save) * 1000
                    if not got:
                        print(f"[保存] 第 {idx} 题未捕获到 saveBatchAnswer 响应", flush=True)
                        save_ok = False
                    elif not saved:
                        print(f"[保存] 第 {idx} 题 saveBatchAnswer 失败: {detail}", flush=True)
                        save_ok = False
                    after_save = get_selected_letters(page)
                    if not all(ch in after_save for ch in letters):
                        print(f"[失败] 第 {idx} 题保存后选中状态异常: {after_save}", flush=True)
                        save_ok = False
                    if not save_ok:
                        break
            else:
                values = item["values"]
                try:
                    wait_for_text_inputs(page)
                except Exception:
                    pass
                fill = fill_text_answer(page, values)
                total_controls = int(fill.get("total") or 0)
                if total_controls == 0:
                    print(f"[失败] 第 {idx} 题未找到可填充的输入控件", flush=True)
                    break
                action = f"fill {total_controls} controls"
                t_save = time.time()
                got, saved, detail = trigger_save(page, idx, save_results)
                save_ms = (time.time() - t_save) * 1000
                if not got:
                    print(f"[保存] 第 {idx} 题未捕获到 saveBatchAnswer 响应", flush=True)
                    save_ok = False
                elif not saved:
                    print(f"[保存] 第 {idx} 题 saveBatchAnswer 失败: {detail}", flush=True)
                    save_ok = False
                state = get_text_fill_state(page)
                if not text_state_contains(state, values):
                    print(f"[失败] 第 {idx} 题保存后文本内容校验未通过", flush=True)
                    save_ok = False
                if not save_ok:
                    break

            next_ok = True
            next_ms = 0.0
            submitted = False
            t_next = time.time()
            action_kind, clicked, btn_label = click_next_or_submit(page, prefer_submit=(idx >= total))
            if not clicked:
                page.wait_for_timeout(500)
                action_kind, clicked, btn_label = click_next_or_submit(page, prefer_submit=(idx >= total))
            next_ms = (time.time() - t_next) * 1000
            if action_kind == "submit" and clicked:
                submitted = True
                checkpoint["submitted"] = True
                print(f"[提交] 第 {idx} 题保存后按钮已变为提交 ({btn_label}), 已点击提交并终止脚本", flush=True)
            elif action_kind == "next" and clicked:
                current_idx = idx + 1 if idx < total else idx
            else:
                next_ok = False
                print(f"[失败] 第 {idx} 题后未找到可用的下一题或提交按钮", flush=True)

            total_ms = (time.time() - t_q) * 1000
            completed += 1
            row = (
                f"Q{idx:02d} mode={mode} answer={item.get('letters') or item.get('values')} "
                f"action={action} save={save_ms:.0f}ms next={next_ms:.0f}ms total={total_ms:.0f}ms "
                f"save_ok={save_ok} next_ok={next_ok} submitted={submitted}"
            )
            rows.append(row)
            mark_completed(idx, row)
            print("[完成] " + row, flush=True)
            if submitted or not next_ok:
                break

        elapsed = time.time() - start_all
        print(f"\n[汇总] 试卷总题数={total}, 请求最多={args.max}, 实际完成={completed}, 总耗时={elapsed:.2f}s", flush=True)
        print(f"[断点] 已保存: {ckpt_path}", flush=True)
        if completed < args.max:
            print(f"[说明] 因当前试卷只有 {total} 题, 无法完成到 {args.max} 题", flush=True)

        if args.headed and args.keep_open > 0:
            print(f"[等待] 浏览器保持打开 {args.keep_open} 秒 ...", flush=True)
            page.wait_for_timeout(int(args.keep_open * 1000))
        browser.close()
        return 0 if completed == planned else 1


if __name__ == "__main__":
    raise SystemExit(main())
