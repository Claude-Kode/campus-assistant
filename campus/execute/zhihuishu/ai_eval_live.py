#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""智慧树 AI 智能体评测任务执行器.

流程:
    打开评测页 -> 开始评测 -> 发送开始考核 -> 多轮读取考官问题并调用本地桥接生成回答
    -> 考官宣布结束后点击结束评测并确认 -> 等待评分/评测报告 -> 保存提交后页面截图和文本.

用法:
    python -m campus.execute.zhihuishu.ai_eval_live --url "<evaluate URL>" --task-id 776261 --run-dir "<课程目录>"
"""

from __future__ import annotations

import argparse
import html
import json
import os
import re
import sys
import time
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
from campus.solve.plain_text import markdown_to_plain  # noqa: E402
from campus.execute.zhihuishu.exam_control import STATE  # noqa: E402
from campus.execute.zhihuishu.exam_plan import post_json  # noqa: E402


def log(task_id: Any, message: str) -> None:
    print(f"[{datetime.now().strftime('%H:%M:%S')}] [ai-eval {task_id}] {message}", flush=True)


def state_path(run_dir: Path, task_id: Any) -> Path:
    return run_dir / f"task_{task_id}.json"


def update_state(run_dir: Path, task_id: Any, **fields: Any) -> None:
    path = state_path(run_dir, task_id)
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


def message_snapshot(page) -> list[dict[str, str]]:
    try:
        return page.evaluate(
            """() => [...document.querySelectorAll('.evaluate-agent-content__message')].map(el => {
              const cls = String(el.className || '');
              const role = cls.includes('--user') ? 'user' : (cls.includes('--agent') ? 'agent' : 'system');
              const content = el.querySelector('.evaluate-agent-content__message-content') || el;
              return {role, text: ((content.innerText || '')).trim()};
            }).filter(m => m.text)"""
        )
    except Exception:
        return []


def agent_message_states(page) -> list[dict[str, Any]]:
    """返回考官消息的正文, 是否流程已完成, 是否仍在加载."""
    try:
        return page.evaluate(
            """() => [...document.querySelectorAll('.evaluate-agent-content__message--agent')].map(el => {
              const content = el.querySelector('.evaluate-agent-content__message-content');
              const toggle = el.querySelector('.agent-workflow__toggle');
              const text = ((content ? content.innerText : '') || '').trim();
              const completed = toggle ? toggle.classList.contains('is-completed') : true;
              const loading = !!el.querySelector('.evaluate-agent-content__message-content--loading');
              return {text, completed, loading};
            })"""
        )
    except Exception:
        return []


def is_placeholder_reply(text: str) -> bool:
    t = re.sub(r"\s+", "", str(text or ""))
    if not t:
        return True
    if t in ("正在工作中...", "正在工作中", "正在处理本轮任务", "思考中...", "正在准备..."):
        return True
    if len(t) < 20 and ("正在" in t or "处理中" in t or "思考中" in t):
        return True
    return False


def wait_composer_ready(page, timeout_s: float = 60) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        try:
            ready = page.evaluate(
                """() => {
                  const ta = document.querySelector('.evaluate-agent-content__textarea');
                  const btn = document.querySelector('.evaluate-agent-content__send-btn');
                  if (!ta || !btn) return false;
                  const r = ta.getBoundingClientRect();
                  if (r.width <= 0 || r.height <= 0) return false;
                  return !ta.disabled;
                }"""
            )
            if ready:
                return True
        except Exception:
            pass
        page.wait_for_timeout(400)
    return False


def wait_agent_reply(page, prev_agent_count: int, timeout_s: float = 240) -> list[dict[str, str]]:
    deadline = time.time() + timeout_s
    last_text = ""
    stable_since = 0.0
    while time.time() < deadline:
        states = agent_message_states(page)
        if len(states) >= prev_agent_count + 1:
            last = states[-1]
            text = str(last.get("text") or "").strip()
            final_ok = bool(last.get("completed")) and not bool(last.get("loading")) and not is_placeholder_reply(text)
            if final_ok:
                if text == last_text:
                    if stable_since and time.time() - stable_since >= 3.0:
                        return message_snapshot(page)
                else:
                    last_text = text
                    stable_since = time.time()
            else:
                last_text = ""
                stable_since = 0.0
        else:
            last_text = ""
            stable_since = 0.0
        page.wait_for_timeout(400)
    return message_snapshot(page)


def send_message(page, text: str) -> None:
    textarea = page.locator(".evaluate-agent-content__textarea").first
    textarea.wait_for(state="visible", timeout=15000)
    textarea.click()
    textarea.fill(text)
    page.wait_for_timeout(300)
    btn = page.locator(".evaluate-agent-content__send-btn").first
    btn.wait_for(state="visible", timeout=5000)
    deadline = time.time() + 8
    while time.time() < deadline:
        if not btn.is_disabled():
            break
        page.wait_for_timeout(150)
    btn.click()


def generate_answer(
    task_id: str,
    round_idx: int,
    question: str,
    history: list[dict[str, str]],
    bridge_url: str,
    timeout: int = 240,
) -> str:
    recent = []
    for msg in history[-8:]:
        who = "考官" if msg.get("role") == "agent" else "学生"
        recent.append(f"{who}: {str(msg.get('text') or '')[:900]}")
    stem = (
        "你正在作为大学生参加《算法分析与设计》课程的 AI 考官评测. "
        "请认真、准确、有条理地回答考官当前问题, 覆盖策略原理, 特点, 适用条件, 时间空间复杂度, 必要时给出简要例子. "
        "如果考官一次提出多个小问必须逐问作答, 不要只答其中一部分, 也不要重复上一轮已经回答过的内容. "
        "回答控制在 300 到 650 字, 使用纯文本分点或分段, 不要使用 Markdown 标记.\n"
        f"对话上下文:\n" + "\n".join(recent) + f"\n考官当前问题:\n{question}"
    )
    url = bridge_url.rstrip("/") + "/answer/batch"
    payload = {
        "items": [
            {
                "id": f"eval-{task_id}-r{round_idx}",
                "stem": html.escape(stem),
                "options": [],
                "kind": "essay",
            }
        ],
        "use_cache": True,
    }
    for attempt in range(2):
        try:
            response = post_json(url, payload, timeout=timeout)
            if response.get("success"):
                item = (response.get("data") or {}).get("items", [{}])[0]
                ans = item.get("answer") or {}
                values = ans.get("text_values") or ans.get("values") or []
                text = markdown_to_plain("\n".join(str(v) for v in values).strip())
                if text:
                    meta = response.get("meta") or {}
                    usage = meta.get("usage") or {}
                    log(
                        task_id,
                        f"第 {round_idx} 轮回答生成完成 长度={len(text)} 调用={meta.get('calls')} "
                        f"input={usage.get('input')} cache_read={usage.get('cache_read')} output={usage.get('output')} reasoning={usage.get('reasoning')}",
                    )
                    return text
            log(task_id, f"第 {round_idx} 轮 AI 生成失败: {json.dumps(response.get('error'), ensure_ascii=False)[:200]}")
        except Exception as exc:
            log(task_id, f"第 {round_idx} 轮 AI 调用异常: {type(exc).__name__}: {exc}")
        time.sleep(2)
    raise RuntimeError(f"第 {round_idx} 轮回答生成失败")


def click_end_and_confirm(page) -> bool:
    end_btn = page.locator(".evaluate-agent-content__end-btn").first
    if end_btn.count() == 0:
        log("eval", "找不到结束评测按钮")
        return False
    try:
        end_btn.click(timeout=5000)
    except Exception:
        page.evaluate("""() => { const b = document.querySelector('.evaluate-agent-content__end-btn'); if (b) b.click(); }""")
    page.wait_for_timeout(900)
    dialog = page.locator(".evaluate-end-confirm").last
    deadline = time.time() + 8
    while time.time() < deadline and dialog.count() == 0:
        page.wait_for_timeout(250)
        dialog = page.locator(".evaluate-end-confirm").last
    if dialog.count() == 0:
        log("eval", "未出现结束确认弹窗")
        return False
    clicked = dialog.evaluate(
        """(root) => {
          const els = [...root.querySelectorAll('button, [role="button"], div, span')].filter(el => {
            const t = (el.innerText || '').trim();
            if (t !== '结束评测') return false;
            const r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0;
          });
          if (!els.length) return false;
          const btn = els.find(el => el.tagName === 'BUTTON') || els[els.length - 1];
          btn.click();
          return true;
        }"""
    )
    return bool(clicked)


def run_ai_eval(
    task_id: str,
    url: str,
    run_dir: Path,
    bridge_url: str = "http://127.0.0.1:8765",
    headed: bool = False,
    state_file: str = str(STATE),
    max_rounds: int = 5,
) -> int:
    run_dir.mkdir(parents=True, exist_ok=True)
    update_state(run_dir, task_id, status="starting", title="AI智能体评测", url=url, error=None)
    transcript: list[dict[str, Any]] = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=not headed)
        context = browser.new_context(
            storage_state=state_file,
            viewport={"width": 1440, "height": 950},
            locale="zh-CN",
        )
        page = context.new_page()
        page.on("dialog", lambda dialog: dialog.accept())
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
            log(task_id, f"打开评测页: {page.url[:160]}")
            # 等待出现开始按钮或已有评测会话的输入框
            try:
                page.wait_for_function(
                    """() => !!document.querySelector('.evaluate-agent__action-button') ||
                              !!document.querySelector('.evaluate-agent-content__textarea')""",
                    timeout=45000,
                )
            except Exception:
                page.wait_for_timeout(3000)
            start_btn = page.locator(".evaluate-agent__action-button").first
            if start_btn.count() > 0 and start_btn.is_visible():
                start_text = (start_btn.inner_text() or "").strip()
                log(task_id, f"点击开始评测按钮: {start_text}")
                start_btn.click()
            else:
                log(task_id, "检测到已有评测会话, 直接继续作答")
            update_state(run_dir, task_id, status="evaluating")
            if not wait_composer_ready(page, timeout_s=45):
                body = page.inner_text("body")[:800]
                raise RuntimeError(f"评测输入框未就绪: {body}")

            # 读取开场白
            deadline = time.time() + 20
            messages = message_snapshot(page)
            while time.time() < deadline and not any(m["role"] == "agent" for m in messages):
                page.wait_for_timeout(500)
                messages = message_snapshot(page)
            log(task_id, f"评测开始, 当前消息数={len(messages)}")
            for m in messages:
                log(task_id, f"  [{m['role']}] {m['text'][:200].replace(chr(10), ' ')}")

            def send_and_wait(text: str, label: str) -> str:
                if not wait_composer_ready(page, timeout_s=60):
                    raise RuntimeError("输入框长时间不可用")
                before_msgs = message_snapshot(page)
                prev_agent_count = len([m for m in before_msgs if m["role"] == "agent" and m["text"].strip()])
                log(task_id, f"发送{label}: {text[:120].replace(chr(10), ' ')}")
                send_message(page, text)
                page.wait_for_timeout(600)
                msgs = wait_agent_reply(page, prev_agent_count, timeout_s=220)
                agents = [m for m in msgs if m["role"] == "agent" and m["text"].strip()]
                if len(agents) <= prev_agent_count:
                    raise RuntimeError("等待考官回复超时")
                reply = agents[-1]["text"].strip()
                transcript.append({"role": "agent", "text": reply})
                log(task_id, f"考官回复: {reply[:600].replace(chr(10), ' ')}")
                return reply

            # 重建已有会话的对话历史
            transcript = [
                {"role": m["role"], "text": m["text"]}
                for m in messages
                if m["role"] in ("agent", "user") and m["text"].strip() and not is_placeholder_reply(m["text"])
            ]
            already_started = any(m["role"] == "user" and m["text"].strip() == "开始考核" for m in messages)
            if already_started:
                log(task_id, "检测到会话已开始过, 从中断处继续未完成的轮次")
                deadline = time.time() + 40
                states = agent_message_states(page)
                while time.time() < deadline:
                    states = agent_message_states(page)
                    if (
                        states
                        and states[-1].get("completed")
                        and not states[-1].get("loading")
                        and not is_placeholder_reply(str(states[-1].get("text") or ""))
                    ):
                        break
                    page.wait_for_timeout(500)
                reply = str(states[-1].get("text") or "").strip() if states else ""
                if not reply:
                    raise RuntimeError("已有会话但无法读取最后一轮考官题目")
                log(task_id, f"当前待回答的考官问题: {reply[:500].replace(chr(10), ' ')}")
            else:
                transcript.append({"role": "user", "text": "开始考核"})
                reply = send_and_wait("开始考核", "开始考核")
                update_state(run_dir, task_id, rounds=0, last_reply=reply[:500])

            for round_idx in range(1, max_rounds + 1):
                if "本次考核到此结束" in reply or "考核到此结束" in reply:
                    log(task_id, "考官已宣布考核结束")
                    break
                answer = generate_answer(task_id, round_idx, reply, transcript, bridge_url)
                transcript.append({"role": "user", "text": answer})
                log(task_id, f"第 {round_idx} 轮学生回答: {answer[:300].replace(chr(10), ' ')}")
                reply = send_and_wait(answer, f"第 {round_idx} 轮回答")
                update_state(run_dir, task_id, rounds=round_idx, last_reply=reply[:500])
                if "本次考核到此结束" in reply or "考核到此结束" in reply:
                    log(task_id, "考官已宣布考核结束")
                    break

            # 保存对话记录
            transcript_path = run_dir / f"task_{task_id}_transcript.json"
            transcript_path.write_text(json.dumps(transcript, ensure_ascii=False, indent=2), encoding="utf-8")
            log(task_id, f"对话记录已保存: {transcript_path} (消息数={len(transcript)})")
            update_state(run_dir, task_id, status="submitting")
            ok = click_end_and_confirm(page)
            if not ok:
                raise RuntimeError("点击结束评测或确认失败")
            log(task_id, "已点击结束评测并确认, 等待评测报告")

            # 等待提交完成和报告渲染
            submit_responses: list[dict[str, Any]] = []

            def on_submit_response(resp) -> None:
                try:
                    if resp.request.method == "POST" and any(
                        k in resp.url.lower() for k in ("task-agent-evaluation", "evaluation", "score", "report", "finish", "end")
                    ):
                        submit_responses.append({"url": resp.url[:200], "status": resp.status})
                except Exception:
                    pass

            page.on("response", on_submit_response)
            deadline = time.time() + 180
            last_body = ""
            stable = 0
            while time.time() < deadline:
                page.wait_for_timeout(2000)
                report_ready = False
                try:
                    panel = page.locator(".evaluate-report-panel").first
                    if panel.count() > 0 and panel.is_visible():
                        panel_text = panel.inner_text() or ""
                        report_ready = "AI评测分数" in panel_text or "评分维度" in panel_text
                except Exception:
                    report_ready = False
                try:
                    body = page.inner_text("body")
                except Exception:
                    body = ""
                if body == last_body:
                    stable += 1
                else:
                    stable = 0
                    last_body = body
                dialog_gone = page.locator(".evaluate-end-confirm").count() == 0
                if dialog_gone and report_ready and stable >= 2:
                    break
            page.wait_for_timeout(3000)
            if submit_responses:
                log(task_id, f"提交阶段接口响应: {submit_responses[-5:]}")
            body_text = page.inner_text("body")
            screenshot = run_dir / f"task_{task_id}_after_submit.png"
            html_path = run_dir / f"task_{task_id}_after_submit.html"
            try:
                page.screenshot(path=str(screenshot), full_page=True)
            except Exception as exc:
                log(task_id, f"截图失败: {exc}")
            try:
                html_path.write_text(page.content(), encoding="utf-8")
            except Exception:
                pass
            update_state(
                run_dir,
                task_id,
                status="done",
                submitted=True,
                page_url=page.url,
                after_submit_text=body_text[:5000],
                screenshot=str(screenshot),
                finished_at=datetime.now().isoformat(timespec="seconds"),
            )
            log(task_id, f"提交后页面URL: {page.url}")
            log(task_id, f"提交后页面文本: {body_text[:1800].replace(chr(10), ' | ')}")
            log(task_id, f"提交后截图: {screenshot}")
            return 0
        except Exception as exc:
            log(task_id, f"失败: {type(exc).__name__}: {exc}")
            update_state(run_dir, task_id, status="failed", error=f"{type(exc).__name__}: {exc}")
            try:
                screenshot = run_dir / f"task_{task_id}_error.png"
                page.screenshot(path=str(screenshot), full_page=True)
                (run_dir / f"task_{task_id}_error.html").write_text(page.content(), encoding="utf-8")
                log(task_id, f"错误截图: {screenshot}")
            except Exception:
                pass
            return 1
        finally:
            try:
                browser.close()
            except Exception:
                pass


def main() -> int:
    parser = argparse.ArgumentParser(description="智慧树 AI 智能体评测任务执行器")
    parser.add_argument("--url", required=True)
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--run-dir", default=str(DATA_DIR / "test_run"))
    parser.add_argument("--bridge-url", default="http://127.0.0.1:8765")
    parser.add_argument("--state", default=str(STATE))
    parser.add_argument("--headed", action="store_true")
    parser.add_argument("--max-rounds", type=int, default=5)
    args = parser.parse_args()
    return run_ai_eval(
        args.task_id,
        args.url,
        Path(args.run_dir),
        bridge_url=args.bridge_url,
        headed=args.headed,
        state_file=args.state,
        max_rounds=args.max_rounds,
    )


if __name__ == "__main__":
    raise SystemExit(main())
