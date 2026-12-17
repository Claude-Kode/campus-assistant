#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""智慧树考试页自动答题脚本 (支持选择题和文本填空题).

功能:
    打开指定考试链接 (使用 campus-agent 里已保存的智慧树登录态),
    切换到指定题号, 点击指定选项字母或填充文本题, 触发保存并校验.
    文本题支持:
      - 普通 input / textarea 填空 (如填空题客观题)
      - CKEditor 5 富文本编辑器 (如问答题, 计算题, 证明题, 填空题主观题)
    不关闭页面 JS, 通过原生 value setter 和键盘输入管线写入, 绕过页面全局 paste/copy 拦截器,
    同时保持 Vue/CKEditor 内部状态可正常保存.

用法:
    python zhs_exam_control.py 1 D
    python zhs_exam_control.py 1 D --headed
    python zhs_exam_control.py 2 --answer "证明: 因为 1+1=2, 所以结论成立."
    python zhs_exam_control.py 2 --answer-file answer.txt
    python zhs_exam_control.py 2 --answer "第一空#@#第二空"
    python -m campus.execute.zhihuishu.exam_control 3 A --url "<考试页 URL>" --timeout 120

依赖:
    Playwright (可使用 项目 .venv 里的环境)
    登录态: 统一从 campus 配置的 .auth/zhihuishu/state.json 读取 (支持 CAMPUS_HOME 覆盖)
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from campus.access.session import platform_state_path
from campus.solve.plain_text import markdown_to_plain

STATE = platform_state_path("zhihuishu")
# 不再内置具体课程考试链接, 单题调试时必须通过 --url 传入
DEFAULT_URL = ""


def wait_exam_ready(page, timeout_ms: int = 20000) -> None:
    """等待题目区域渲染完成 (兼容选择题和填空/问答等文本题)."""
    page.wait_for_function(
        """() => {
          const visible = (el) => {
            const r = el.getBoundingClientRect();
            if (r.width <= 0 || r.height <= 0) return false;
            const s = window.getComputedStyle(el);
            return s.display !== 'none' && s.visibility !== 'hidden';
          };
          const labels = [...document.querySelectorAll('label')].filter(el => {
            if (!visible(el)) return false;
            const t = (el.innerText || '').trim();
            return /^[A-Z]$/.test(t);
          });
          if (labels.length >= 2) return true;
          const area = document.querySelector('.question-area-content');
          if (!area || !area.innerText || area.innerText.trim().length < 2) return false;
          const editables = [...area.querySelectorAll(
            'input:not([type="file"]):not([type="hidden"]), textarea, [contenteditable="true"]'
          )].filter(el => {
            if (!visible(el) || el.disabled || el.readOnly) return false;
            if (el.closest('.ck-toolbar, [role="toolbar"], .ck-balloon-panel')) return false;
            if (el.tagName === 'INPUT') {
              const type = (el.getAttribute('type') || 'text').toLowerCase();
              return ['', 'text', 'search', 'number', 'tel', 'url', 'email'].includes(type) && !el.hidden;
            }
            return true;
          });
          return editables.length > 0;
        }""",
        timeout=timeout_ms,
    )
    page.wait_for_timeout(500)


def get_current_question_text(page) -> str:
    try:
        return page.evaluate(
            """() => {
              const area = document.querySelector('.question-area-content');
              return area ? (area.innerText || '').trim().slice(0, 80) : '';
            }"""
        )
    except Exception:
        return ""


def goto_question(page, question_no: int) -> bool:
    """点击答题卡上的题号按钮切换到指定题."""
    clicked = page.evaluate(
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
        question_no,
    )
    if not clicked:
        # 兜底: 通过上一题 / 下一题按钮切换
        for _ in range(question_no - 1):
            ok = page.evaluate(
                """() => {
                  const btn = [...document.querySelectorAll('button, div, span')].find(el => {
                    const t = (el.innerText || '').trim();
                    const r = el.getBoundingClientRect();
                    return t === '下一题' && r.width > 0 && r.height > 0;
                  });
                  if (!btn) return false;
                  btn.click();
                  return true;
                }"""
            )
            if not ok:
                return False
            page.wait_for_timeout(800)
    page.wait_for_timeout(900)
    try:
        page.wait_for_load_state("networkidle", timeout=3000)
    except Exception:
        pass
    try:
        wait_exam_ready(page, timeout_ms=8000)
    except Exception:
        pass
    return True


def get_selected_letters(page) -> list[str]:
    """读取当前题目已选中的选项字母.

    智慧树选项为 label > div(字母), 选中时字母 div 的 class 含 bg-mainBg.
    """
    return page.evaluate(
        """() => {
          const labels = [...document.querySelectorAll('label')].filter(el => {
            const r = el.getBoundingClientRect();
            const first = el.querySelector('div');
            const t = first ? (first.innerText || '').trim() : '';
            return r.width > 0 && r.height > 0 && /^[A-Z]$/.test(t);
          });
          const selected = [];
          for (const el of labels) {
            const first = el.querySelector('div');
            const letter = (first.innerText || '').trim();
            const cls = (first.className || '').toString();
            const textCls = (el.querySelector('span') && el.querySelector('span').className || '').toString();
            if (cls.includes('bg-mainBg') || cls.includes('text-white') || textCls.includes('text-mainBg')) {
              selected.push(letter);
            }
          }
          return [...new Set(selected)];
        }"""
    )


def select_option(page, letter: str) -> bool:
    """点击当前题目的指定选项."""
    letter = letter.strip().upper()
    return bool(
        page.evaluate(
            """(letter) => {
              const labels = [...document.querySelectorAll('label')].filter(el => {
                const r = el.getBoundingClientRect();
                const first = el.querySelector('div');
                const t = first ? (first.innerText || '').trim() : '';
                return r.width > 0 && r.height > 0 && t === letter;
              });
              if (!labels.length) return false;
              labels[labels.length - 1].click();
              return true;
            }""",
            letter,
        )
    )


def wait_selected(page, letter: str, timeout_s: float = 5.0) -> bool:
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if letter in get_selected_letters(page):
            return True
        page.wait_for_timeout(200)
    return False


def wait_for_text_inputs(page, timeout_ms: int = 8000) -> None:
    """等待文本题输入框或富文本编辑器完成初始化."""
    page.wait_for_function(
        """() => {
          const area = document.querySelector('.question-area-content');
          if (!area) return false;
          const visible = (el) => {
            const r = el.getBoundingClientRect();
            if (r.width <= 0 || r.height <= 0) return false;
            const s = window.getComputedStyle(el);
            return s.display !== 'none' && s.visibility !== 'hidden';
          };
          const inputs = [...area.querySelectorAll('input, textarea')].filter(el => {
            if (!visible(el) || el.disabled || el.readOnly) return false;
            if (el.closest('.ck-toolbar, [role="toolbar"], .ck-balloon-panel')) return false;
            if (el.tagName === 'INPUT') {
              const type = (el.getAttribute('type') || 'text').toLowerCase();
              return ['', 'text', 'search', 'number', 'tel', 'url', 'email'].includes(type) && !el.hidden;
            }
            return true;
          });
          const editors = [...area.querySelectorAll('[contenteditable="true"]')].filter(el => {
            if (!visible(el)) return false;
            return !el.closest('.ck-toolbar, [role="toolbar"], .ck-balloon-panel');
          });
          return inputs.length > 0 || editors.length > 0;
        }""",
        timeout=timeout_ms,
    )
    page.wait_for_timeout(300)


def fill_text_answer(page, answers: list[str]) -> dict:
    """向当前文本题填充答案.

    优化点: 不关闭页面 JS, 也不触发被禁止的 paste 事件.
    - 普通 input / textarea: 用原生 value setter 赋值并派发 input/change 事件, Vue 状态可正常更新.
    - CKEditor 5 富文本 (问答题/计算题/证明题/主观填空): 用键盘事件逐行 insert_text, 走编辑器正常输入管线,
      页面全局注册的 copy/paste/cut/contextmenu 拦截器不会触发.
    """
    # 智慧树文本工作台不渲染 Markdown, 写入前统一转为纯文本
    parts = [markdown_to_plain(str(x)) for x in answers]
    plain = page.evaluate(
        """(answers) => {
          const area = document.querySelector('.question-area-content') || document;
          const visible = (el) => {
            const r = el.getBoundingClientRect();
            if (r.width <= 0 || r.height <= 0) return false;
            const s = window.getComputedStyle(el);
            return s.display !== 'none' && s.visibility !== 'hidden';
          };
          const fields = [...area.querySelectorAll('input, textarea')].filter(el => {
            if (!visible(el) || el.disabled || el.readOnly) return false;
            if (el.closest('.ck-toolbar, [role="toolbar"], .ck-balloon-panel')) return false;
            if (el.tagName === 'INPUT') {
              const type = (el.getAttribute('type') || 'text').toLowerCase();
              return ['', 'text', 'search', 'number', 'tel', 'url', 'email'].includes(type) && !el.hidden;
            }
            return true;
          });
          const values = [];
          fields.forEach((el, idx) => {
            const val = idx < answers.length ? String(answers[idx]) : '';
            const proto = el.tagName === 'TEXTAREA' ? HTMLTextAreaElement.prototype : HTMLInputElement.prototype;
            const setter = Object.getOwnPropertyDescriptor(proto, 'value') && Object.getOwnPropertyDescriptor(proto, 'value').set;
            el.focus();
            if (setter) setter.call(el, val); else el.value = val;
            try {
              el.dispatchEvent(new InputEvent('input', { bubbles: true, inputType: 'insertText', data: val }));
            } catch (e) {
              el.dispatchEvent(new Event('input', { bubbles: true }));
            }
            el.dispatchEvent(new Event('change', { bubbles: true }));
            el.dispatchEvent(new Event('blur', { bubbles: true }));
            el.blur();
            values.push((el.value || '').slice(0, 120));
          });
          return { count: fields.length, values };
        }""",
        parts,
    )

    editors_info = {"count": 0, "values": []}
    editor_locator = page.locator(".question-area-content .ck-editor__editable[contenteditable='true']:visible")
    editor_count = editor_locator.count()
    if editor_count == 0:
        editor_locator = page.locator(".question-area-content [contenteditable='true']:visible")
        editor_count = editor_locator.count()
    if editor_count > 0:
        editor_values = []
        for idx in range(editor_count):
            part = parts[idx] if idx < len(parts) else ""
            loc = editor_locator.nth(idx)
            loc.click(timeout=5000)
            page.wait_for_timeout(120)
            # 清空旧内容, 走键盘编辑路径, 不触发 paste 拦截
            page.keyboard.press("Control+A")
            page.keyboard.press("Backspace")
            page.wait_for_timeout(80)
            text = part.replace("\r\n", "\n").replace("\r", "\n")
            lines = text.split("\n")
            for li, line in enumerate(lines):
                if line:
                    page.keyboard.insert_text(line)
                if li < len(lines) - 1:
                    page.keyboard.press("Enter")
            page.wait_for_timeout(180)
            try:
                editor_values.append((loc.inner_text(timeout=3000) or "").strip()[:200])
            except Exception:
                editor_values.append("")
        editors_info = {"count": editor_count, "values": editor_values}
        page.evaluate("document.activeElement && document.activeElement.blur && document.activeElement.blur()")
        page.wait_for_timeout(300)

    total = int(plain.get("count") or 0) + int(editors_info.get("count") or 0)
    return {
        "total": total,
        "plain": plain,
        "editors": editors_info,
    }


def get_text_fill_state(page) -> dict:
    """读取当前题所有文本框的值, 用于保存后校验."""
    return page.evaluate(
        """() => {
          const area = document.querySelector('.question-area-content') || document;
          const visible = (el) => {
            const r = el.getBoundingClientRect();
            return r.width > 0 && r.height > 0;
          };
          const plainInputs = [...area.querySelectorAll('input, textarea')].filter(el => {
            if (!visible(el) || el.disabled || el.readOnly) return false;
            if (el.closest('.ck-toolbar, [role="toolbar"], .ck-balloon-panel')) return false;
            if (el.tagName === 'INPUT') {
              const type = (el.getAttribute('type') || 'text').toLowerCase();
              return ['', 'text', 'search', 'number', 'tel', 'url', 'email'].includes(type) && !el.hidden;
            }
            return true;
          }).map(el => (el.value || '').slice(0, 20000));
          const editors = [...area.querySelectorAll('[contenteditable="true"]')].filter(el => {
            if (!visible(el)) return false;
            return !el.closest('.ck-toolbar, [role="toolbar"], .ck-balloon-panel');
          }).map(el => (el.innerText || '').trim().slice(0, 20000));
          return { plainInputs, editors };
        }"""
    )


def handle_submit_confirm(page, timeout_s: float = 2.0) -> str:
    """提交后如果出现二次确认弹窗, 自动点击确定/确认按钮. 返回点击的按钮文本或空串."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        clicked_text = page.evaluate(
            """() => {
              const isUsable = (el) => {
                const r = el.getBoundingClientRect();
                if (r.width <= 0 || r.height <= 0) return false;
                if (el.disabled) return false;
                if (el.matches(':disabled, [disabled], [aria-disabled="true"], .disabled')) return false;
                const style = window.getComputedStyle(el);
                return style.pointerEvents !== 'none' && style.visibility !== 'hidden' && style.display !== 'none';
              };
              const dialogs = [...document.querySelectorAll(
                '[role="dialog"], .el-message-box, .el-dialog, .el-overlay-message-box, .ant-modal, .modal'
              )].filter(el => {
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0;
              });
              const scope = dialogs.length ? dialogs[dialogs.length - 1] : document;
              const labels = ['确定', '确认', '确认提交', '提交', '交卷'];
              const candidates = [...scope.querySelectorAll('button, div, span, a')].filter(el => {
                if (!isUsable(el)) return false;
                const t = (el.innerText || '').trim();
                return labels.includes(t);
              });
              if (!candidates.length) return '';
              // 优先 button, 否则取最内层/最后一个候选
              const btn = candidates.find(el => el.tagName === 'BUTTON') || candidates[candidates.length - 1];
              const text = (btn.innerText || '').trim();
              btn.click();
              return text;
            }"""
        )
        if clicked_text:
            return str(clicked_text)
        page.wait_for_timeout(150)
    return ""


def click_next_or_submit(page, prefer_submit: bool = False) -> tuple[str, bool, str]:
    """点击 "下一题" 或 "提交" 按钮.

    返回 (action, clicked, label):
        action = "next" | "submit" | "none"
        clicked: 是否实际点击
        label: 实际点击的按钮文字
    当页面已经到最后一题, 下一题按钮不可用/变成提交按钮时, 自动点击提交并返回 "submit".
    """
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
              const all = [...document.querySelectorAll('button, div, span, a')].filter(el => {
                return (el.innerText || '').trim() === label;
              });
              const buttons = all.filter(el => el.tagName === 'BUTTON');
              const target = buttons.find(isUsable) || all.find(isUsable) || null;
              if (target) return target;
            }
            return null;
          };
          const nextBtn = findUsable(['下一题']);
          const submitBtn = findUsable(['提交', '提交作业', '交卷', '确认提交']);
          if (preferSubmit && submitBtn) {
            submitBtn.click();
            return { action: 'submit', clicked: true, label: (submitBtn.innerText || '').trim() };
          }
          if (nextBtn) {
            nextBtn.click();
            return { action: 'next', clicked: true, label: (nextBtn.innerText || '').trim() };
          }
          if (submitBtn) {
            submitBtn.click();
            return { action: 'submit', clicked: true, label: (submitBtn.innerText || '').trim() };
          }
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
        page.wait_for_timeout(600)
        confirm = handle_submit_confirm(page)
        if confirm:
            print(f"[提交] 已点击确认按钮: {confirm}", flush=True)
        page.wait_for_timeout(1200)
        try:
            page.wait_for_load_state("networkidle", timeout=3000)
        except Exception:
            pass
        return "submit", True, label

    page.wait_for_timeout(900)
    try:
        page.wait_for_load_state("networkidle", timeout=3000)
    except Exception:
        pass
    return "next", True, label


def click_next_question(page) -> tuple[bool, bool]:
    """兼容旧接口: 只处理下一题/最后提交, 返回 (是否找到, 是否成功点击)."""
    action, clicked, _label = click_next_or_submit(page)
    return action != "none", clicked


def wait_for_save_result(page, save_results: list[tuple[bool, str]], before_count: int, timeout_s: float = 5.0) -> tuple[bool, str, bool]:
    """等待 saveBatchAnswer 响应出现. 返回 (是否收到新响应, 是否成功, 详情)."""
    deadline = time.time() + timeout_s
    while time.time() < deadline:
        if len(save_results) > before_count:
            ok, detail = save_results[-1]
            return True, ok, detail
        page.wait_for_timeout(120)
    return False, False, ""


def parse_text_answers(raw_answers: list[str], answer_file: str | None) -> list[str]:
    parts: list[str] = []
    for item in raw_answers or []:
        parts.extend(str(item).split("#@#"))
    if answer_file:
        content = Path(answer_file).read_text(encoding="utf-8")
        if "#@#" in content:
            parts.extend(content.split("#@#"))
        else:
            parts.append(content)
    return parts


def main() -> int:
    parser = argparse.ArgumentParser(description="智慧树考试页自动答题脚本 (支持选择题和文本填空题)")
    parser.add_argument("question", type=int, help="题号 (从 1 开始)")
    parser.add_argument("option", nargs="?", help="选择题选项字母, 例如 A/B/C/D; 文本题可省略")
    parser.add_argument("--answer", action="append", default=[], help="文本题答案, 可重复指定, 或用 #@# 分隔多个空")
    parser.add_argument("--answer-file", help="从 UTF-8 文本文件读取文本题答案")
    parser.add_argument("--url", default=DEFAULT_URL, help="考试页 URL")
    parser.add_argument("--headed", action="store_true", help="显示浏览器窗口 (默认无头模式)")
    parser.add_argument("--keep-open", type=float, default=0, help="操作后保持浏览器打开的秒数")
    parser.add_argument("--timeout", type=int, default=60, help="页面加载超时秒数")
    parser.add_argument("--state", default=str(STATE), help="Playwright storage_state 路径")
    parser.add_argument("--no-next", action="store_true", help="保存后不自动点击下一题")
    args = parser.parse_args()
    if not args.url:
        print("错误: 请通过 --url 指定考试页地址")
        return 2

    text_answers = parse_text_answers(args.answer, args.answer_file)
    text_mode = bool(args.answer or args.answer_file)
    if args.option and text_mode:
        print("错误: 选项字母和 --answer/--answer-file 不能同时使用")
        return 2
    if not args.option and not text_mode:
        print("错误: 请提供选项字母 (如 1 D) 或使用 --answer/--answer-file 填充文本题")
        return 2

    letter = ""
    if not text_mode:
        letter = (args.option or "").strip().upper()
        if not (len(letter) == 1 and "A" <= letter <= "Z"):
            print("错误: 选项必须是单个字母 A-Z")
            return 2
    if not Path(args.state).exists():
        print(f"错误: 找不到登录态文件 {args.state}")
        return 2

    saved_requests: list[str] = []
    save_results: list[tuple[bool, str]] = []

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
            u = resp.url
            if resp.request.method == "POST" and any(k in u.lower() for k in ("answer", "save", "submit", "exam")):
                saved_requests.append(f"{resp.status} {u[:160]}")
            if "saveBatchAnswer" in u:
                ok = False
                detail = ""
                try:
                    payload = resp.json()
                    detail = json.dumps(payload, ensure_ascii=False)[:200]
                    ok = resp.status == 200 and payload.get("code") == 0 and payload.get("data") is True
                except Exception as exc:
                    detail = f"解析失败: {exc}"
                save_results.append((ok, detail))

        page.on("response", on_response)
        print(f"[打开] {args.url}", flush=True)
        page.goto(args.url, wait_until="domcontentloaded", timeout=args.timeout * 1000)
        wait_exam_ready(page)
        print(f"[页面] 标题={page.title()} 当前URL={page.url}", flush=True)

        print(f"[切换] 第 {args.question} 题 ...", flush=True)
        if not goto_question(page, args.question):
            print(f"错误: 找不到第 {args.question} 题的题号按钮")
            browser.close()
            return 1
        print(f"[切换] 完成, 当前题面片段: {get_current_question_text(page)!r}", flush=True)

        ok = False
        if not text_mode:
            before = get_selected_letters(page)
            print(f"[状态] 点击前已选: {before or '无'}", flush=True)
            if letter in before:
                print(f"[点击] 第 {args.question} 题已是 {letter}, 无需重复点击", flush=True)
                ok = True
                save_ok = True
                save_detail = "页面已选中该选项, 无需重复保存"
                after_save = before
                print(f"[保存] {save_detail}", flush=True)
            else:
                print(f"[点击] 第 {args.question} 题选择 {letter} ...", flush=True)
                if not select_option(page, letter):
                    print(f"错误: 找不到选项 {letter}")
                    browser.close()
                    return 1

                ok = wait_selected(page, letter)
                after = get_selected_letters(page)
                print(f"[状态] 点击后已选: {after or '无'}", flush=True)

                # 智慧树在切换题号或翻题时才会把当前题的选项保存到服务端, 这里点击一次当前题号触发 saveBatchAnswer
                save_before = len(save_results)
                save_triggered = goto_question(page, args.question)
                got_save, save_ok, save_detail = wait_for_save_result(page, save_results, save_before)
                if not save_triggered:
                    print("[保存] 触发保存失败: 找不到题号按钮", flush=True)
                elif not got_save:
                    print("[保存] 未捕获到 saveBatchAnswer 响应", flush=True)
                else:
                    print(f"[保存] saveBatchAnswer 成功={save_ok}: {save_detail}", flush=True)

                # 保存后重新检查页面选中状态
                after_save = get_selected_letters(page)
                print(f"[状态] 保存后已选: {after_save or '无'}", flush=True)
                ok = ok and save_ok and letter in after_save
                print(f"[保存] 捕获到 POST 请求: {saved_requests or '无'}", flush=True)
            if ok:
                print(f"[成功] 第 {args.question} 题已选中并保存 {letter}", flush=True)
            else:
                print(f"[失败] 第 {args.question} 题未能成功选中并保存 {letter}", flush=True)
        else:
            print(f"[填充] 第 {args.question} 题为文本题, 准备填充 {len(text_answers)} 个答案段 ...", flush=True)
            try:
                wait_for_text_inputs(page)
            except Exception:
                print("[填充] 未检测到文本输入框或富文本编辑器", flush=True)
            fill = fill_text_answer(page, text_answers)
            plain = fill["plain"]
            editors = fill["editors"]
            print(f"[填充] 普通输入框={plain.get('count', 0)}, 富文本编辑器={editors.get('count', 0)}", flush=True)
            if plain.get("count"):
                print(f"[填充] 普通输入框内容预览: {plain.get('values')}", flush=True)
            if editors.get("count"):
                print(f"[填充] 富文本编辑器内容预览: {editors.get('values')}", flush=True)
            filled_count = int(fill.get("total") or 0)
            if filled_count == 0:
                print(f"[失败] 第 {args.question} 题未找到可填充的输入控件", flush=True)
                ok = False
            else:
                save_before = len(save_results)
                save_triggered = goto_question(page, args.question)
                got_save, save_ok, save_detail = wait_for_save_result(page, save_results, save_before)
                if not save_triggered:
                    print("[保存] 触发保存失败: 找不到题号按钮", flush=True)
                elif not got_save:
                    print("[保存] 未捕获到 saveBatchAnswer 响应", flush=True)
                else:
                    print(f"[保存] saveBatchAnswer 成功={save_ok}: {save_detail}", flush=True)
                state = get_text_fill_state(page)
                print(f"[状态] 保存后普通输入框: {state.get('plainInputs')}", flush=True)
                print(f"[状态] 保存后富文本编辑器: {[x[:80] for x in state.get('editors', [])]}", flush=True)
                after_filled = bool(state.get("plainInputs") or state.get("editors"))
                ok = save_ok and after_filled
                print(f"[保存] 捕获到 POST 请求: {saved_requests or '无'}", flush=True)
            if ok:
                print(f"[成功] 第 {args.question} 题文本内容已填充并保存", flush=True)
            else:
                print(f"[失败] 第 {args.question} 题文本内容未能成功填充并保存", flush=True)

        if ok and not args.no_next:
            before_text = get_current_question_text(page)
            action, clicked, label = click_next_or_submit(page)
            after_text = get_current_question_text(page)
            if action == "submit" and clicked:
                print(f"[提交] 下一题按钮已变为提交 ({label}), 已点击并终止脚本", flush=True)
            elif action == "next" and clicked:
                changed = "已切换到下一题" if after_text != before_text else "已点击下一题按钮"
                print(f"[下一题] {changed}, 当前题面片段: {after_text!r}", flush=True)
            elif action == "none" and not clicked:
                print("[下一题] 未找到可用的下一题或提交按钮 (可能已经提交/已到最后一题)", flush=True)
            else:
                print("[下一题] 按钮点击失败", flush=True)

        if args.headed and args.keep_open > 0:
            print(f"[等待] 浏览器保持打开 {args.keep_open} 秒 ...", flush=True)
            page.wait_for_timeout(int(args.keep_open * 1000))

        browser.close()
        return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
