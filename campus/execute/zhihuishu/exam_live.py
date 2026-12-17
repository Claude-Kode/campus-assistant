#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""智慧树实时任务执行器: 从任务详情进入补交考试, 抓题 -> 批量 AI -> 作答 -> 保存 -> 提交.

一次处理一个任务, 跑完保持进程状态, 适合由外层调度器并发拉起.

用法:
    python -m campus.execute.zhihuishu.exam_live --detail-url "<testDetail URL>" --task-id 867404
    python -m campus.execute.zhihuishu.exam_live --detail-url "..." --task-id 903250 --stay-open 30
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


from campus.config import DATA_DIR
from campus.solve.cache import atomic_write_json  # noqa: E402
from campus.execute.zhihuishu.exam_control import (  # noqa: E402
    STATE,
    click_next_or_submit,
    fill_text_answer,
    get_current_question_text,
    get_selected_letters,
    get_text_fill_state,
    goto_question,
    handle_submit_confirm,
    select_option,
    wait_exam_ready,
    wait_for_save_result,
    wait_for_text_inputs,
    wait_selected,
)
from campus.solve.plain_text import markdown_to_plain  # noqa: E402
from campus.execute.zhihuishu.exam_batch import text_state_contains  # noqa: E402
from campus.execute.zhihuishu.exam_plan import build_item_from_question, post_json  # noqa: E402

RUN_DIR = Path(os.environ.get("ZHS_RUN_DIR") or (DATA_DIR / "test_run"))


def set_run_dir(path: Path) -> None:
    """切换当前课程的任务状态输出目录."""
    global RUN_DIR
    RUN_DIR = Path(path)


def log(task_id: Any, message: str) -> None:
    line = f"[{datetime.now().strftime('%H:%M:%S')}] [task {task_id}] {message}"
    print(line, flush=True)


def state_path(task_id: Any) -> Path:
    return RUN_DIR / f"task_{task_id}.json"


def update_state(task_id: Any, **fields: Any) -> None:
    path = state_path(task_id)
    data: dict[str, Any] = {}
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            data = {}
    data.update(fields)
    data["updated_at"] = datetime.now().isoformat(timespec="seconds")
    try:
        atomic_write_json(path, data)
    except Exception:
        pass


def _click_question_number(page, idx: int) -> bool:
    return bool(
        page.evaluate(
            """(i) => {
              const els = [...document.querySelectorAll('*')].filter(el => {
                const t = (el.innerText || '').trim();
                if (t !== String(i) || el.children.length !== 0) return false;
                const r = el.getBoundingClientRect();
                return r.width >= 20 && r.width <= 44 && r.height >= 20 && r.height <= 44 && r.x > 0 && r.y > 0;
              });
              if (!els.length) return false;
              els[els.length - 1].click();
              return true;
            }""",
            idx,
        )
    )


def _fast_trigger_save(page, idx: int, save_results: list[tuple[bool, str]], retries: int = 1) -> tuple[bool, bool, str]:
    got = ok = False
    detail = ""
    for attempt in range(retries + 1):
        before = len(save_results)
        if not _click_question_number(page, idx):
            got, ok, detail = False, False, "找不到当前题号按钮"
        else:
            got, ok, detail = wait_for_save_result(page, save_results, before, timeout_s=4.0)
        if got and ok:
            return got, ok, detail
        if attempt < retries:
            page.wait_for_timeout(200)
    return got, ok, detail


def _fast_click_next_or_submit(page, prefer_submit: bool) -> tuple[str, bool, str]:
    prev_text = get_current_question_text(page)
    result = page.evaluate(
        """(preferSubmit) => {
          const isUsable = (el) => {
            const r = el.getBoundingClientRect();
            if (r.width <= 0 || r.height <= 0) return false;
            if (el.disabled) return false;
            if (el.matches(':disabled, [disabled], [aria-disabled="true"], .disabled')) return false;
            const style = window.getComputedStyle(el);
            if (style.pointerEvents === 'none' || style.visibility === 'hidden' || style.display === 'none') return false;
            if (el.className && /disabled/i.test(el.className.toString())) return false;
            return true;
          };
          const findUsable = (labels) => {
            for (const label of labels) {
              const all = [...document.querySelectorAll('button, div, span, a')].filter(el => (el.innerText || '').trim() === label);
              const buttons = all.filter(el => el.tagName === 'BUTTON');
              const target = buttons.find(isUsable) || all.find(isUsable) || null;
              if (target) return target;
            }
            return null;
          };
          const nextBtn = findUsable(['下一题']);
          const submitBtn = findUsable(['提交', '提交作业', '交卷', '确认提交']);
          if (preferSubmit && submitBtn) { submitBtn.click(); return { action: 'submit', clicked: true, label: (submitBtn.innerText || '').trim() }; }
          if (nextBtn) { nextBtn.click(); return { action: 'next', clicked: true, label: (nextBtn.innerText || '').trim() }; }
          if (submitBtn) { submitBtn.click(); return { action: 'submit', clicked: true, label: (submitBtn.innerText || '').trim() }; }
          return { action: 'none', clicked: false, label: '' };
        }""",
        prefer_submit,
    )
    action = str((result or {}).get("action") or "none")
    clicked = bool((result or {}).get("clicked"))
    label = str((result or {}).get("label") or "")
    if not clicked:
        return "none", False, label
    if action == "submit":
        page.wait_for_timeout(500)
        confirm = handle_submit_confirm(page)
        if confirm:
            log("", f"已点击确认按钮: {confirm}")
        page.wait_for_timeout(800)
        return "submit", True, label
    # next: 等待题面变化, 最多 3 秒
    deadline = time.time() + 3
    while time.time() < deadline:
        page.wait_for_timeout(100)
        if get_current_question_text(page) != prev_text:
            break
    return "next", True, label


def _fast_goto_question(page, idx: int) -> bool:
    prev_text = get_current_question_text(page)
    if not _click_question_number(page, idx):
        return goto_question(page, idx)
    deadline = time.time() + 3
    while time.time() < deadline:
        page.wait_for_timeout(80)
        text = get_current_question_text(page)
        if text and text != prev_text:
            break
    return True


def enter_exam_from_detail(page, detail_url: str, task_id: Any) -> None:
    log(task_id, "打开任务详情页")
    page.goto(detail_url, wait_until="domcontentloaded", timeout=60000)
    try:
        page.wait_for_selector(".info-btn", timeout=20000)
    except Exception:
        pass
    page.wait_for_timeout(1000)

    start_info: dict[str, Any] = {}

    def on_start(resp):
        if "startPullPaper" in resp.url:
            try:
                start_info["status"] = resp.status
                start_info["body"] = resp.json()
            except Exception:
                start_info["status"] = resp.status

    page.on("response", on_start)
    try:
        navigated = False
        for attempt in range(1, 3):
            # 点击 去补交
            clicked = page.evaluate(
                """() => {
                  const els = [...document.querySelectorAll('.info-btn, button, div, span')]
                    .filter(el => (el.innerText || '').trim() === '去补交');
                  const usable = els.filter(el => {
                    const r = el.getBoundingClientRect();
                    return r.width > 0 && r.height > 0;
                  });
                  if (!usable.length) return false;
                  usable[usable.length - 1].click();
                  return true;
                }"""
            )
            if not clicked:
                if attempt == 1:
                    page.wait_for_timeout(1500)
                    continue
                raise RuntimeError("未找到 去补交 按钮")
            page.wait_for_timeout(800)
            # 点击 我已知悉
            confirmed = page.evaluate(
                """() => {
                  const els = [...document.querySelectorAll('button, div, span, a')]
                    .filter(el => (el.innerText || '').trim() === '我已知悉');
                  const usable = els.filter(el => {
                    const r = el.getBoundingClientRect();
                    return r.width > 0 && r.height > 0;
                  });
                  if (!usable.length) return false;
                  const btn = usable.find(el => el.tagName === 'BUTTON') || usable[usable.length - 1];
                  btn.click();
                  return true;
                }"""
            )
            if not confirmed:
                raise RuntimeError("未找到 我已知悉 按钮")
            log(task_id, f"已点击 我已知悉 (第 {attempt} 次), 等待进入试卷")
            deadline = time.time() + 45
            while time.time() < deadline:
                if "examloop.zhihuishu.com" in page.url:
                    navigated = True
                    break
                page.wait_for_timeout(300)
            if navigated:
                break
            log(task_id, f"第 {attempt} 次未进入试卷, startPullPaper={json.dumps(start_info, ensure_ascii=False)[:300]}")
            try:
                log(task_id, "当前页面文本: " + page.inner_text("body")[:250].replace("\n", " | "))
            except Exception:
                pass
            page.wait_for_timeout(1500)
        if not navigated:
            raise RuntimeError(f"未进入 examloop 试卷页, 当前 URL={page.url}, startPullPaper={json.dumps(start_info, ensure_ascii=False)[:300]}")
    finally:
        try:
            page.remove_listener("response", on_start)
        except Exception:
            pass
    page.wait_for_load_state("domcontentloaded", timeout=30000)
    try:
        wait_exam_ready(page, timeout_ms=20000)
    except Exception:
        pass
    page.wait_for_timeout(800)
    log(task_id, f"已进入试卷页: {page.url}")


def collect_questions(page, state: dict[str, Any], task_id: Any) -> list[dict[str, Any]]:
    """收集答题卡和全部题目原始数据."""
    deadline = time.time() + 30
    while time.time() < deadline and not state.get("answer_sheet"):
        page.wait_for_timeout(300)
    sheet = state.get("answer_sheet") or {}
    parts = (sheet.get("data") or {}).get("partSheetVos") or []
    ordered_ids: list[int] = []
    for part in sorted(parts, key=lambda p: int(p.get("sort") or 0)):
        for q in sorted(part.get("questionSheetVos") or [], key=lambda q: int(q.get("sort") or 0)):
            qid = q.get("questionId")
            if qid is not None:
                ordered_ids.append(int(qid))
    if not ordered_ids:
        # 兜底: 从页面题号估计
        raise RuntimeError("未获取到答题卡或题目列表")
    total = len(ordered_ids)
    log(task_id, f"答题卡题目数={total}")
    state["total"] = total
    qinfos = state.setdefault("qinfo", {})
    # 初始页面可能已有第 1 题数据, 逐题点击抓取缺失题目
    for idx, qid in enumerate(ordered_ids, 1):
        if qid in qinfos:
            continue
        if not _click_question_number(page, idx):
            # 尝试原有 goto_question
            goto_question(page, idx)
        wait_until = time.time() + 12
        while time.time() < wait_until and qid not in qinfos:
            page.wait_for_timeout(150)
        if qid not in qinfos:
            log(task_id, f"警告: 第 {idx} 题 questionId={qid} 未捕获到 getExamQuestionInfo")
    questions: list[dict[str, Any]] = []
    for idx, qid in enumerate(ordered_ids, 1):
        payload = qinfos.get(qid)
        if not isinstance(payload, dict):
            payload = {"id": qid, "content": "", "questionType": 0, "questionTypeName": "未知"}
        questions.append({"apiOrder": idx, "payload": payload})
    type_counts: dict[str, int] = {}
    for q in questions:
        p = q["payload"]
        name = str(p.get("questionTypeName") or p.get("questionType"))
        type_counts[name] = type_counts.get(name, 0) + 1
    log(task_id, f"题目抓取完成, 题型分布={type_counts}")
    update_state(task_id, total=total, type_counts=type_counts)
    return questions


def solve_questions_via_bridge(
    questions: list[dict[str, Any]],
    task_id: Any,
    bridge_url: str,
    timeout: int = 900,
) -> dict[int, dict[str, Any]]:
    items = []
    kinds: dict[int, str] = {}
    for raw_q in questions:
        idx = int(raw_q["apiOrder"])
        payload = raw_q["payload"]
        item = build_item_from_question(idx, payload)
        items.append(item)
        kinds[idx] = item["kind"]
    url = bridge_url.rstrip("/") + "/answer/batch"
    log(task_id, f"请求桥接批量作答, 题数={len(items)}")
    t0 = time.time()
    response = post_json(url, {"items": items, "use_cache": True}, timeout=timeout)
    plan: dict[int, dict[str, Any]] = {}
    data = response.get("data") or {}
    for api_item in data.get("items") or []:
        idx = int(api_item.get("id"))
        ans = api_item.get("answer") or {}
        kind = kinds.get(idx, ans.get("kind") or "essay")
        letters = "".join(ans.get("letters") or []).upper()
        values = ans.get("values") or ans.get("text_values") or []
        if letters:
            mode = "choice"
        else:
            mode = "text"
            # 智慧树文本工作台不渲染 Markdown, 文本答案统一转为纯文本
            values = [markdown_to_plain(str(x)) for x in values]
        plan[idx] = {
            "index": idx,
            "kind": kind,
            "mode": mode,
            "letters": letters,
            "values": [str(x) for x in values],
            "valid": bool(ans.get("valid")),
            "errors": ans.get("errors") or [],
            "cache_hit": bool(api_item.get("cache_hit")),
        }
    meta = response.get("meta") or {}
    usage = meta.get("usage") or {}
    elapsed = time.time() - t0
    log(
        task_id,
        f"AI 完成耗时={elapsed:.1f}s 调用={meta.get('calls')} 命中缓存={meta.get('cache_hits')} "
        f"input={usage.get('input')} cache_read={usage.get('cache_read')} output={usage.get('output')} reasoning={usage.get('reasoning')}",
    )
    invalid = [idx for idx, p in plan.items() if not p.get("valid")]
    if invalid:
        log(task_id, f"警告: 未通过校验题号={invalid}")
    update_state(
        task_id,
        ai_done=True,
        ai_elapsed=round(elapsed, 2),
        ai_calls=meta.get("calls"),
        cache_hits=meta.get("cache_hits"),
        usage=usage,
        invalid=invalid,
    )
    return plan


def execute_plan(
    page,
    plan: dict[int, dict[str, Any]],
    total: int,
    save_results: list[tuple[bool, str]],
    task_id: Any,
) -> bool:
    current_idx = 0
    submitted = False
    for idx in range(1, total + 1):
        t_q = time.time()
        item = plan.get(idx)
        if not item:
            raise RuntimeError(f"第 {idx} 题缺少答案计划")
        if current_idx != idx:
            if not _fast_goto_question(page, idx):
                raise RuntimeError(f"无法切换到第 {idx} 题")
            current_idx = idx
        if not item.get("valid", True):
            raise RuntimeError(f"第 {idx} 题答案未通过校验: {item.get('errors')}")
        mode = item["mode"]
        if mode == "choice":
            letters = item["letters"]
            before = get_selected_letters(page)
            need_click = [ch for ch in letters if ch not in before]
            if not need_click and all(ch in before for ch in letters):
                # 重新进入已有作答的试卷时, 正确答案往往已保存; 不改动就无需触发保存
                pass
            else:
                for ch in need_click:
                    if not select_option(page, ch):
                        raise RuntimeError(f"第 {idx} 题找不到选项 {ch}")
                for ch in letters:
                    if not wait_selected(page, ch):
                        raise RuntimeError(f"第 {idx} 题未检测到选项 {ch} 被选中")
                got, ok, detail = _fast_trigger_save(page, idx, save_results, retries=1)
                if not (got and ok):
                    raise RuntimeError(f"第 {idx} 题保存失败: got={got} ok={ok} {detail}")
                after_save = get_selected_letters(page)
                if not all(ch in after_save for ch in letters):
                    raise RuntimeError(f"第 {idx} 题保存后选中状态异常: {after_save}")
        else:
            values = item["values"]
            try:
                wait_for_text_inputs(page, timeout_ms=5000)
            except Exception:
                pass
            state_before = get_text_fill_state(page)
            if text_state_contains(state_before, values):
                # 已有保存内容与目标一致, 跳过重复填充和保存
                pass
            else:
                fill = fill_text_answer(page, values)
                if int(fill.get("total") or 0) == 0:
                    raise RuntimeError(f"第 {idx} 题未找到可填充控件")
                got, ok, detail = _fast_trigger_save(page, idx, save_results, retries=1)
                if not (got and ok):
                    raise RuntimeError(f"第 {idx} 题保存失败: got={got} ok={ok} {detail}")
                # 保存响应可能早于富文本 DOM 回填完成, 短轮询等待内容就绪
                validated = False
                for _ in range(25):
                    state = get_text_fill_state(page)
                    if text_state_contains(state, values):
                        validated = True
                        break
                    page.wait_for_timeout(120)
                if not validated:
                    state = get_text_fill_state(page)
                    raise RuntimeError(f"第 {idx} 题文本保存后校验失败, state={state}")
        log(task_id, f"第 {idx}/{total} 题作答并保存完成 ({mode}, {time.time() - t_q:.1f}s)")
        action, clicked, label = _fast_click_next_or_submit(page, prefer_submit=(idx >= total))
        if not clicked:
            page.wait_for_timeout(400)
            action, clicked, label = _fast_click_next_or_submit(page, prefer_submit=(idx >= total))
        if action == "submit" and clicked:
            submitted = True
            log(task_id, f"第 {idx} 题保存后已点击提交 ({label})")
            break
        if action == "next" and clicked:
            current_idx = idx + 1
            continue
        raise RuntimeError(f"第 {idx} 题后未找到可用的下一题或提交按钮")
    return submitted


def run_exam_task(
    task_id: Any,
    detail_url: str,
    bridge_url: str = "http://127.0.0.1:8765",
    headed: bool = False,
    stay_open: float = 0.0,
    state_file: str = str(STATE),
) -> int:
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    update_state(task_id, status="starting", title="", detail_url=detail_url, error=None)
    response_state: dict[str, Any] = {
        "answer_sheet": None,
        "qinfo": {},
        "user_info": None,
        "save_results": [],
    }
    entered = False
    completed = False
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not headed)
        context = browser.new_context(
            storage_state=state_file,
            viewport={"width": 1440, "height": 900},
            locale="zh-CN",
        )
        page = context.new_page()
        page.on("dialog", lambda dialog: dialog.accept())

        def on_response(resp):
            url = resp.url
            try:
                if "getAnswerSheetInformation" in url:
                    response_state["answer_sheet"] = resp.json()
                elif "getExamQuestionInfo" in url:
                    body = resp.json()
                    data = body.get("data") or {}
                    qid = data.get("id")
                    if qid is not None:
                        response_state["qinfo"][int(qid)] = data
                elif "getExamTestUserInfo" in url:
                    response_state["user_info"] = resp.json()
                elif "saveBatchAnswer" in url:
                    ok = False
                    detail = ""
                    try:
                        payload = resp.json()
                        detail = json.dumps(payload, ensure_ascii=False)[:160]
                        ok = resp.status == 200 and payload.get("code") == 0 and payload.get("data") is True
                    except Exception as exc:
                        detail = f"解析失败: {exc}"
                    response_state["save_results"].append((ok, detail))
            except Exception:
                pass

        page.on("response", on_response)
        try:
            enter_exam_from_detail(page, detail_url, task_id)
            entered = True
            update_state(task_id, status="entered_exam", exam_url=page.url)
            questions = collect_questions(page, response_state, task_id)
            update_state(task_id, status="ai_running")
            plan = solve_questions_via_bridge(questions, task_id, bridge_url)
            update_state(task_id, status="answering")
            submitted = execute_plan(page, plan, len(questions), response_state["save_results"], task_id)
            if submitted:
                page.wait_for_timeout(1500)
                try:
                    page.wait_for_load_state("networkidle", timeout=5000)
                except Exception:
                    pass
                body_text = ""
                try:
                    body_text = page.inner_text("body")[:500]
                except Exception:
                    pass
                log(task_id, f"提交后页面片段: {body_text.replace(chr(10), ' | ')[:200]}")
                update_state(task_id, status="done", submitted=True, finished_at=datetime.now().isoformat(timespec="seconds"))
                completed = True
            else:
                update_state(task_id, status="not_submitted")
                log(task_id, "未完成提交")
            if stay_open > 0:
                log(task_id, f"保持页面打开 {stay_open} 秒")
                page.wait_for_timeout(int(stay_open * 1000))
            return 0 if submitted else 1
        except Exception as exc:
            log(task_id, f"失败: {type(exc).__name__}: {exc}")
            update_state(task_id, status="failed", error=f"{type(exc).__name__}: {exc}", entered_exam=entered)
            try:
                if entered:
                    page.screenshot(path=str(RUN_DIR / f"task_{task_id}_error.png"))
                    (RUN_DIR / f"task_{task_id}_error.html").write_text(page.content(), encoding="utf-8")
            except Exception:
                pass
            if entered:
                # 已进入补交试卷后不能直接关闭页面, 否则平台会视为提交.
                # 失败时保留浏览器并等待人工处理或 stop 文件.
                stop_file = RUN_DIR / f"task_{task_id}.stop"
                log(task_id, f"已进入试卷, 保留页面不关闭, 等待 {stop_file} 后退出")
                deadline = time.time() + 6 * 3600
                while time.time() < deadline and not stop_file.exists():
                    try:
                        page.wait_for_timeout(1000)
                    except Exception:
                        break
            return 1
        finally:
            if not entered or completed or (RUN_DIR / f"task_{task_id}.stop").exists():
                try:
                    browser.close()
                except Exception:
                    pass


def main() -> int:
    parser = argparse.ArgumentParser(description="智慧树实时任务执行器 (单任务)")
    parser.add_argument("--detail-url", required=True, help="testDetail 任务详情页 URL")
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--bridge-url", default="http://127.0.0.1:8765")
    parser.add_argument("--headed", action="store_true")
    parser.add_argument("--stay-open", type=float, default=0)
    parser.add_argument("--state", default=str(STATE))
    parser.add_argument("--run-dir", default="", help="课程隔离的状态输出目录")
    args = parser.parse_args()
    if args.run_dir:
        set_run_dir(Path(args.run_dir))
    return run_exam_task(
        args.task_id,
        args.detail_url,
        bridge_url=args.bridge_url,
        headed=args.headed,
        stay_open=args.stay_open,
        state_file=args.state,
    )


if __name__ == "__main__":
    raise SystemExit(main())
