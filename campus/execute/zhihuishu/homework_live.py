#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""智慧树作业详情页实时执行器 (noSubjectExam).

流程:
    打开作业页 -> 读取作业描述和附件 PDF -> AI 生成答案/报告
    -> 生成 docx 附件 -> 填写 CKEditor -> 上传附件 -> 提交作业.

失败时如果页面已打开会保留浏览器等待 stop 文件, 避免误关页面.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.request
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

from playwright.sync_api import sync_playwright

try:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
except Exception:
    pass


from campus import settings
from campus.config import DATA_DIR
from campus.solve.cache import atomic_write_json  # noqa: E402
from campus.solve.plain_text import markdown_to_plain  # noqa: E402
from campus.execute.zhihuishu.exam_control import STATE  # noqa: E402
from campus.execute.zhihuishu.exam_plan import post_json  # noqa: E402

RUN_DIR = Path(os.environ.get("ZHS_RUN_DIR") or (DATA_DIR / "test_run"))
ASSET_DIR = RUN_DIR / "homework_assets"


def set_run_dir(path: Path) -> None:
    """切换当前任务状态和附件输出目录."""
    global RUN_DIR, ASSET_DIR
    RUN_DIR = Path(path)
    ASSET_DIR = RUN_DIR / "homework_assets"


def get_student_profile() -> dict[str, str]:
    """从环境变量读取当前测试账号资料, 不在代码里写死姓名学号."""
    return {
        "name": (os.environ.get("ZHS_STUDENT_NAME") or "").strip(),
        "student_no": (os.environ.get("ZHS_STUDENT_NO") or "").strip(),
        "class_name": (os.environ.get("ZHS_CLASS_NAME") or "").strip(),
    }

FILE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": settings.url("zhihuishu"),
}


def log(task_id: Any, message: str) -> None:
    line = f"[{datetime.now().strftime('%H:%M:%S')}] [hw {task_id}] {message}"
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


def write_docx(path: Path, title: str, body: str) -> None:
    """生成最小可用的 docx 文档."""
    path.parent.mkdir(parents=True, exist_ok=True)
    clean = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", sanitize_text(body or ""))
    lines = [title.strip()] + clean.splitlines()
    paragraphs = []
    for line in lines:
        text = escape(line)
        paragraphs.append(
            f'<w:p><w:r><w:t xml:space="preserve">{text}</w:t></w:r></w:p>'
        )
    document_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        "<w:body>" + "".join(paragraphs) + '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/></w:sectPr></w:body></w:document>'
    )
    content_types = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
        '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
        '<Default Extension="xml" ContentType="application/xml"/>'
        '<Override PartName="/word/document.xml" ContentType="application/vnd.openxmlformats-officedocument.wordprocessingml.document.main+xml"/>'
        "</Types>"
    )
    rels = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
        '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="word/document.xml"/>'
        "</Relationships>"
    )
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("[Content_Types].xml", content_types)
        zf.writestr("_rels/.rels", rels)
        zf.writestr("word/document.xml", document_xml)


def download_pdf(url: str, dst: Path) -> Path | None:
    if dst.exists() and dst.stat().st_size > 0:
        return dst
    try:
        dst.parent.mkdir(parents=True, exist_ok=True)
        req = urllib.request.Request(url, headers=FILE_HEADERS)
        with urllib.request.urlopen(req, timeout=30) as resp:
            dst.write_bytes(resp.read())
        return dst
    except Exception as exc:
        log("pdf", f"下载失败 {url[:100]}: {exc}")
        return None


def sanitize_text(text: str) -> str:
    """移除 PDF 提取或模型输出中可能出现的孤立代理字符, 避免 UTF-8 编码失败."""
    try:
        return (text or "").encode("utf-8", "ignore").decode("utf-8")
    except Exception:
        return str(text or "")


def extract_pdf_text(path: Path) -> str:
    try:
        from pypdf import PdfReader

        reader = PdfReader(str(path))
        parts = []
        for page in reader.pages:
            try:
                parts.append(page.extract_text() or "")
            except Exception:
                pass
        return sanitize_text("\n".join(parts).strip())
    except Exception as exc:
        log("pdf", f"解析失败 {path.name}: {exc}")
        return ""


def escape_angle_brackets(text: str) -> str:
    text = sanitize_text(text)
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def _signature_text(profile: dict[str, str]) -> str:
    parts = []
    if profile.get("name"):
        parts.append(f"姓名{profile['name']}")
    if profile.get("student_no"):
        parts.append(f"学号{profile['student_no']}")
    if profile.get("class_name"):
        parts.append(f"班级{profile['class_name']}")
    return ", ".join(parts)


def build_ai_prompt(
    title: str,
    description: str,
    attachments: list[dict[str, Any]],
    task_id: str,
    profile: dict[str, str] | None = None,
) -> str:
    profile = profile or get_student_profile()
    signature = _signature_text(profile)
    lines = [
        "你正在完成一份智慧树平台上的课程作业. 请直接给出可以提交的完整答案内容, 不要输出 JSON 以外的解释文字.",
        "排版要求: 严格使用纯文本, 不要使用 Markdown 标记(如 # 标题, ** 加粗, 表格竖线 |, 代码围栏 ```, 反引号等); 需要表格时每行写成 '列名: 值; 列名: 值' 的形式; 代码直接逐行书写, 不要加围栏.",
        f"作业标题: {title}",
        "作业描述:",
        description.strip() or "(无文字描述)",
    ]
    if signature:
        lines.append(f"如作业要求署名, 统一使用账号信息: {signature}; 不得编造其他姓名学号.")
    if attachments:
        lines.append("作业附件资料:")
        for att in attachments:
            if att.get("text"):
                txt = str(att["text"])[:12000]
                lines.append(f"--- 附件 {att.get('fileName') or att.get('name')} 内容开始 ---")
                lines.append(txt)
                lines.append("--- 附件内容结束 ---")
    # 按任务描述判断呈现形式, 不绑定具体课程
    if any(k in title for k in ["小论文", "应用案例", "应用作业", "实验", "报告"]):
        lines.extend(
            [
                "要求: 写一份结构完整的实验或应用报告, 包含问题背景, 原理与方法, 实验设计或数据处理, 结果数值, 分析与结论. 如涉及编程, 在报告末尾附上完整可运行代码. 控制在 4000 字以内, 重点清晰.",
            ]
        )
    elif any(k in (title + description) for k in ["题", "拍照上传", "解答", "计算", "证明"]):
        lines.extend(
            [
                "要求: 写出完整的解题过程和最终结果. 如果题目包含多个小问, 逐问作答. 控制在 3500 字以内.",
            ]
        )
    else:
        lines.extend(["要求: 直接给出完整可提交的作业答案, 控制在 3500 字以内."])
    return "\n".join(lines)


def solve_with_bridge(prompt: str, task_id: str, bridge_url: str, timeout: int = 900) -> str:
    url = bridge_url.rstrip("/") + "/answer/batch"
    item = {
        "id": task_id,
        "stem": escape_angle_brackets(prompt),
        "options": [],
        "kind": "essay",
    }
    log(task_id, f"请求 AI 生成作业内容, prompt长度={len(prompt)}")
    t0 = time.time()
    response = post_json(url, {"items": [item], "use_cache": True}, timeout=timeout)
    if not response.get("success"):
        raise RuntimeError(f"AI 生成失败: {json.dumps(response.get('error'), ensure_ascii=False)[:300]}")
    api_item = response["data"]["items"][0]
    ans = api_item.get("answer") or {}
    values = ans.get("text_values") or ans.get("values") or []
    text = sanitize_text("\n".join(str(v) for v in values).strip())
    if not text:
        raise RuntimeError("AI 返回空文本")
    # 智慧树文本工作台和 CKEditor 不渲染 Markdown, 写入页面和 docx 前统一转为纯文本
    text = markdown_to_plain(text)
    meta = response.get("meta") or {}
    usage = meta.get("usage") or {}
    elapsed = time.time() - t0
    log(
        task_id,
        f"AI 完成耗时={elapsed:.1f}s 调用={meta.get('calls')} 命中缓存={meta.get('cache_hits')} "
        f"input={usage.get('input')} cache_read={usage.get('cache_read')} output={usage.get('output')} reasoning={usage.get('reasoning')} 文本长度={len(text)}",
    )
    update_state(
        task_id,
        ai_done=True,
        ai_elapsed=round(elapsed, 2),
        usage=usage,
        answer_length=len(text),
    )
    return text


def fill_ckeditor(page, text: str) -> None:
    loc = page.locator(".ck-editor__editable[contenteditable='true']:visible").first
    loc.wait_for(state="visible", timeout=15000)
    loc.click()
    page.wait_for_timeout(200)
    page.keyboard.press("Control+A")
    page.keyboard.press("Backspace")
    page.wait_for_timeout(100)
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    # CKEditor 输入上限 10000 字, 留出余量
    if len(normalized) > 9000:
        normalized = normalized[:9000]
    lines = normalized.split("\n")
    for li, line in enumerate(lines):
        if line:
            page.keyboard.insert_text(line)
        if li < len(lines) - 1:
            page.keyboard.press("Enter")
    page.wait_for_timeout(400)
    page.evaluate("document.activeElement && document.activeElement.blur && document.activeElement.blur()")
    page.wait_for_timeout(300)


def upload_attachment(page, file_path: Path, task_id: str, upload_state: dict[str, Any]) -> None:
    # 找到附件上传的 qqfile input
    loc = page.locator('input[type="file"][name="qqfile"]').first
    if loc.count() == 0:
        loc = page.locator('input[type="file"]:not(.ck-hidden)').first
    if loc.count() == 0:
        raise RuntimeError("未找到附件上传 input")
    log(task_id, f"上传附件: {file_path.name} ({file_path.stat().st_size} bytes)")
    loc.set_input_files(str(file_path))
    deadline = time.time() + 30
    uploaded = False
    while time.time() < deadline:
        page.wait_for_timeout(500)
        try:
            body = page.inner_text("body")
        except Exception:
            body = ""
        if file_path.name in body:
            uploaded = True
            break
        if upload_state.get("responses"):
            uploaded = True
            break
    if not uploaded:
        raise RuntimeError("附件上传超时, 页面未出现文件名")
    page.wait_for_timeout(1000)
    log(task_id, f"附件上传完成, 响应数={len(upload_state.get('responses') or [])}")


def click_submit_and_confirm(page, task_id: str, submit_state: dict[str, Any]) -> None:
    # 点击顶部 提交作业
    clicked = page.evaluate(
        """() => {
          const els = [...document.querySelectorAll('.homework-but, button, div, span, a')]
            .filter(el => (el.innerText || '').trim() === '提交作业');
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
        raise RuntimeError("未找到 提交作业 按钮")
    log(task_id, "已点击 提交作业, 等待确认或提交结果")
    deadline = time.time() + 25
    clicked_confirm = 0
    while time.time() < deadline:
        page.wait_for_timeout(500)
        if submit_state.get("submit_ok"):
            return
        # 点击可见弹窗中的正向确认按钮. 只点击弹窗内部按钮, 避免反复点顶部标题栏的 提交作业
        clicked_label = page.evaluate(
            """() => {
              const style = (el) => {
                const r = el.getBoundingClientRect();
                if (r.width <= 0 || r.height <= 0) return false;
                const s = window.getComputedStyle(el);
                return s.display !== 'none' && s.visibility !== 'hidden' && s.pointerEvents !== 'none';
              };
              const dialogs = [...document.querySelectorAll('.el-overlay, .el-dialog, .el-message-box, [role="dialog"], .tip-confirm-dialog')]
                .filter(el => style(el));
              const scopes = dialogs.filter(el => {
                const r = el.getBoundingClientRect();
                return r.width > 40 && r.height > 40;
              });
              if (!scopes.length) return '';
              const buttons = [];
              for (const scope of scopes) {
                for (const el of scope.querySelectorAll('button, .comfirm, .el-button, span, div')) {
                  if (!style(el)) continue;
                  const text = (el.innerText || '').trim();
                  if (text.length <= 8) buttons.push({el, text});
                }
              }
              const deny = new Set(['取消', '暂不进入', '保存退出', '再检查检查', '关闭', '返回', '提交作业']);
              const prio = ['确定', '确认', '确认提交', '确定提交', '提交'];
              for (const label of prio) {
                const cands = buttons.filter(x => x.text === label && !deny.has(x.text));
                if (!cands.length) continue;
                // 优先最内层且最后一个可见元素
                const el = cands[cands.length - 1].el;
                el.click();
                return label;
              }
              return '';
            }"""
        )
        if clicked_label:
            clicked_confirm += 1
            log(task_id, f"点击确认按钮: {clicked_label}")
            submit_state["confirm_clicks"] = clicked_confirm
            page.wait_for_timeout(800)
        # 检查页面是否已经提示成功/跳到结果
        try:
            body = page.inner_text("body")
        except Exception:
            body = ""
        if any(k in body for k in ["提交成功", "已提交", "查看详情", "查看提交", "任务完成", "提交时间", "已批阅", "等待批阅"]):
            submit_state["submit_ok"] = True
            return
    if not submit_state.get("submit_ok"):
        try:
            log(task_id, "提交后页面片段: " + page.inner_text("body")[:400].replace("\n", " | "))
        except Exception:
            pass
        raise RuntimeError("提交确认后未检测到成功状态")


def run_homework_task(
    task_id: str,
    task_url: str,
    title: str = "",
    bridge_url: str = "http://127.0.0.1:8765",
    headed: bool = False,
    state_file: str = str(STATE),
) -> int:
    RUN_DIR.mkdir(parents=True, exist_ok=True)
    ASSET_DIR.mkdir(parents=True, exist_ok=True)
    update_state(task_id, status="starting", title=title, url=task_url, error=None)
    response_state: dict[str, Any] = {
        "qinfo": None,
        "base_info": None,
        "group_config": None,
        "upload_responses": [],
        "submit_ok": False,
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
                if "getExamQuestionInfo" in url and response_state["qinfo"] is None:
                    response_state["qinfo"] = resp.json()
                elif "openExamNewDetail" in url and response_state["base_info"] is None:
                    response_state["base_info"] = resp.json()
                elif "get-group-test-config" in url and response_state["group_config"] is None:
                    response_state["group_config"] = resp.json()
                elif "saveAnswer" in url or "submitAI" in url:
                    try:
                        payload = resp.json()
                    except Exception:
                        payload = None
                    log(task_id, f"接口 {url.split('/')[-1].split('?')[0]} -> {json.dumps(payload, ensure_ascii=False)[:160] if payload is not None else resp.status}")
                    if "submitAI" in url and isinstance(payload, dict) and payload.get("code") in (0, 200):
                        response_state["submit_ok"] = True
                elif any(k in url.lower() for k in ["upload", "file/save", "qqfile"]) and resp.request.method == "POST":
                    try:
                        payload = resp.json()
                    except Exception:
                        payload = None
                    response_state["upload_responses"].append({"url": url, "status": resp.status, "body": payload})
                    log(task_id, f"上传响应 {url[:120]} -> {json.dumps(payload, ensure_ascii=False)[:180] if payload is not None else resp.status}")
            except Exception:
                pass

        page.on("response", on_response)
        try:
            log(task_id, f"打开作业页: {task_url[:120]}")
            page.goto(task_url, wait_until="domcontentloaded", timeout=60000)
            page.wait_for_selector(".ck-editor__editable[contenteditable='true']", timeout=20000)
            page.wait_for_timeout(2000)
            entered = True
            update_state(task_id, status="reading")
            # 等待关键接口数据
            wait_until = time.time() + 8
            while time.time() < wait_until and response_state["qinfo"] is None:
                page.wait_for_timeout(300)
            qinfo = (response_state["qinfo"] or {}).get("data") or {}
            base_info = (response_state["base_info"] or {}).get("data") or {}
            group_config = (response_state["group_config"] or {}).get("data") or {}

            desc_text = ""
            desc_html = ""
            try:
                desc_loc = page.locator(".exam-desc").first
                if desc_loc.count():
                    desc_text = desc_loc.inner_text().strip()
                    desc_html = desc_loc.inner_html()
            except Exception:
                pass
            if not desc_text:
                desc_text = qinfo.get("examDesc") or base_info.get("taskDescribe") or ""
                desc_text = re.sub(r"<[^>]+>", " ", str(desc_text))
            if not title:
                title = qinfo.get("examTitle") or base_info.get("taskName") or ""
            log(task_id, f"作业描述长度={len(desc_text)}, 标题={title}")

            # 处理附件 PDF
            attachments: list[dict[str, Any]] = []
            file_vos = qinfo.get("dataFileVos") or []
            for idx, item in enumerate(file_vos or [], 1):
                if not isinstance(item, dict):
                    continue
                file_url = str(item.get("fileUrl") or "")
                file_name = str(item.get("fileName") or f"attachment_{idx}.pdf")
                rec = {"fileName": file_name, "fileUrl": file_url, "text": ""}
                if file_url.lower().split("?")[0].endswith(".pdf"):
                    dst = ASSET_DIR / f"task_{task_id}_prompt_{idx}.pdf"
                    pdf_path = download_pdf(file_url, dst)
                    if pdf_path:
                        rec["text"] = extract_pdf_text(pdf_path)
                        log(task_id, f"附件 {file_name} 提取文本长度={len(rec['text'])}")
                attachments.append(rec)

            profile = get_student_profile()
            prompt = build_ai_prompt(title, desc_text, attachments, task_id, profile=profile)
            answer_text = solve_with_bridge(prompt, task_id, bridge_url)
            update_state(task_id, status="writing_answer", answer_preview=answer_text[:200])

            # 生成 docx 附件, 文件名由账号资料和任务标题动态生成
            safe_title = re.sub(r'[\\/:*?"<>|\s]+', "_", title or "").strip("_")[:24] or "作业答案"
            if profile.get("name") and profile.get("student_no"):
                docx_name = f"{profile['name']}_{profile['student_no']}_{safe_title}.docx"
            else:
                docx_name = f"task_{task_id}_{safe_title}.docx"
            docx_path = ASSET_DIR / docx_name
            write_docx(docx_path, title or "作业答案", answer_text)
            log(task_id, f"已生成 docx: {docx_path.name} size={docx_path.stat().st_size}")

            # 填写编辑器
            fill_ckeditor(page, answer_text)
            try:
                editor_text = page.locator(".ck-editor__editable[contenteditable='true']").first.inner_text()
            except Exception:
                editor_text = ""
            log(task_id, f"编辑器填写完成, 预览={editor_text[:60].replace(chr(10), ' ')}")
            update_state(task_id, status="uploading")

            # 是否要求附件
            need_file = int(base_info.get("isDataFile") or 0) == 1 or int(group_config.get("dataFileCount") or 0) > 0 or int(group_config.get("isDataFile") or 0) == 1
            if need_file:
                upload_attachment(page, docx_path, task_id, {"responses": response_state["upload_responses"]})
            else:
                log(task_id, "该作业不需要附件, 跳过上传")

            update_state(task_id, status="submitting")
            click_submit_and_confirm(page, task_id, response_state)
            page.wait_for_timeout(1500)
            if not response_state["submit_ok"]:
                # 等待 submitAI 响应
                deadline = time.time() + 10
                while time.time() < deadline and not response_state["submit_ok"]:
                    page.wait_for_timeout(300)
            if response_state["submit_ok"]:
                body_text = ""
                try:
                    body_text = page.inner_text("body")[:400]
                except Exception:
                    pass
                log(task_id, f"提交成功, 页面片段: {body_text.replace(chr(10), ' | ')[:200]}")
                update_state(task_id, status="done", submitted=True, finished_at=datetime.now().isoformat(timespec="seconds"))
                completed = True
                return 0
            raise RuntimeError("未捕获到 submitAI 成功响应")
        except Exception as exc:
            log(task_id, f"失败: {type(exc).__name__}: {exc}")
            update_state(task_id, status="failed", error=f"{type(exc).__name__}: {exc}", entered_page=entered)
            try:
                if entered:
                    page.screenshot(path=str(RUN_DIR / f"task_{task_id}_error.png"))
                    (RUN_DIR / f"task_{task_id}_error.html").write_text(page.content(), encoding="utf-8")
            except Exception:
                pass
            if entered:
                stop_file = RUN_DIR / f"task_{task_id}.stop"
                log(task_id, f"保留页面不关闭, 等待 {stop_file} 后退出")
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
    parser = argparse.ArgumentParser(description="智慧树作业详情页实时执行器")
    parser.add_argument("--task-id", required=True)
    parser.add_argument("--url", required=True)
    parser.add_argument("--title", default="")
    parser.add_argument("--bridge-url", default="http://127.0.0.1:8765")
    parser.add_argument("--headed", action="store_true")
    parser.add_argument("--state", default=str(STATE))
    parser.add_argument("--run-dir", default="", help="课程隔离的状态与附件目录")
    args = parser.parse_args()
    if args.run_dir:
        set_run_dir(Path(args.run_dir))
    return run_homework_task(
        args.task_id,
        args.url,
        title=args.title,
        bridge_url=args.bridge_url,
        headed=args.headed,
        state_file=args.state,
    )


if __name__ == "__main__":
    raise SystemExit(main())
