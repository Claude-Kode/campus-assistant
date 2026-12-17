#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""智慧树平台适配器.

职责:
    - 从配置的 onlineweb 首页动态发现当前测试账号的课程
    - 按课程序号或名称筛选课程, 强制课程范围隔离
    - 进入课程的任务·作业·考试页面, 动态发现任务并捕获详情链接
    - 区分可操作试卷, 可操作作业, 已完成和已过期任务
    - 提供测试账号资料读取, 不在业务代码中写死课程或学生信息
"""

from __future__ import annotations

import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright

from campus import settings
from campus.access.session import platform_account_info, platform_state_path
from campus.task.contracts import TaskError, TaskNeedsLogin

ENTRY_URL = settings.url("zhihuishu_onlineweb")
WEB_BASE = settings.url("zhihuishu").rstrip("/")
LOGIN_URL_HINTS = (
    settings.host("zhihuishu_login"),
    "passport.zhihuishu.com/login",
    "passport.zhihuishu.com/",
)
SUPPORTED_TASK_TYPE_HINTS = ("作业", "考试", "测试", "试卷")
UNSUPPORTED_TASK_TYPE_HINTS = ("知识点", "通知", "探究", "AI智能体", "智能体")
ACTION_HINTS = ("去补交", "去完成", "去提交", "去作答", "开始", "继续", "提交作业", "重新作答")


class ZhihuishuError(TaskError):
    """智慧树平台适配错误."""


class ZhihuishuNeedsLogin(TaskNeedsLogin, ZhihuishuError):
    """登录态失效, 需要人工登录."""


def _state_file(state_file: str | Path | None = None) -> Path:
    path = Path(state_file) if state_file else platform_state_path("zhihuishu")
    if not path.exists():
        raise ZhihuishuNeedsLogin(f"没有智慧树登录态: {path}\n请先运行: uv run campus zhs login")
    return path


def _is_login_page(page) -> bool:
    try:
        url = page.url or ""
        if any(hint in url for hint in LOGIN_URL_HINTS):
            return True
        if page.locator(".el-form-item.school, input[placeholder='请输入您的学号']").count() > 0:
            return True
    except Exception:
        return True
    return False


def _ensure_not_login(page, hint: str = "") -> None:
    if _is_login_page(page):
        raise ZhihuishuNeedsLogin(
            "智慧树登录态已失效, 页面跳转到了登录页"
            + (f" ({hint})" if hint else "")
            + "\n请先运行: uv run campus zhs login"
        )


def _new_browser_context(pw, state_file: Path, headed: bool = False):
    browser = pw.chromium.launch(headless=not headed)
    context = browser.new_context(
        storage_state=str(state_file),
        viewport={"width": 1440, "height": 1000},
        locale="zh-CN",
    )
    return browser, context


def _fetch_account_profile(page) -> dict[str, Any]:
    profile: dict[str, Any] = {}
    try:
        result = page.evaluate(
            """async (infoUrl) => {
              try {
                const r = await fetch(infoUrl + '?time=' + Date.now(), {credentials: 'include'});
                const j = await r.json();
                return j && j.result ? j.result : {};
              } catch (e) { return {}; }
            }""",
            settings.url("zhihuishu_login_info"),
        )
        if isinstance(result, dict):
            if result.get("realName"):
                profile["name"] = str(result["realName"]).strip()
            if result.get("uuid"):
                profile["uuid"] = str(result["uuid"]).strip()
    except Exception:
        pass
    if not profile.get("name"):
        try:
            text = page.locator(".user-logo_name").first.inner_text(timeout=2000).strip()
            if text:
                profile["name"] = text
        except Exception:
            pass
    cred_info = platform_account_info("zhihuishu")
    if cred_info.get("student_no") and not profile.get("student_no"):
        profile["student_no"] = cred_info["student_no"]
    if cred_info.get("class_name") and not profile.get("class_name"):
        profile["class_name"] = cred_info["class_name"]
    return profile


def discover_courses(
    state_file: str | Path | None = None,
    headed: bool = False,
    timeout_ms: int = 60000,
) -> dict[str, Any]:
    """打开智慧树 onlinestuh5 首页, 从页面底部动态发现课程列表."""
    state = _state_file(state_file)
    with sync_playwright() as pw:
        browser, context = _new_browser_context(pw, state, headed=headed)
        try:
            page = context.new_page()
            page.goto(ENTRY_URL, wait_until="domcontentloaded", timeout=timeout_ms)
            page.wait_for_timeout(4000)
            _ensure_not_login(page, "onlinestuh5")
            profile = _fetch_account_profile(page)

            def read_courses() -> list[dict[str, Any]]:
                return page.evaluate(
                    """() => {
                      const seen = new Map();
                      for (const a of document.querySelectorAll('a[href*="/singleCourse/"]')) {
                        const href = a.href || '';
                        const m = href.match(/\\/singleCourse\\/[^/]+\\/(\\d+)\\/(\\d+)/);
                        if (!m) continue;
                        const key = m[1] + '/' + m[2];
                        let card = a.closest('.ai-course-card-item, .course-card-item, [class*="course-card"], .datalist');
                        if (!card) card = a.parentElement && a.parentElement.parentElement ? a.parentElement.parentElement : a.parentElement;
                        const cardText = (card ? card.innerText : a.innerText || '')
                          .split('\\n').map(s => s.trim()).filter(Boolean);
                        const nameEl = card ? card.querySelector('.courseName') : null;
                        const name = (nameEl ? nameEl.innerText : a.innerText || '').trim() || (cardText[0] || '');
                        if (!cardText.length && !name) continue;
                        const exist = seen.get(key);
                        if (!exist) {
                          seen.set(key, {href, courseId: m[1], classId: m[2], name, cardText});
                        } else if (!exist.name && name) {
                          exist.name = name;
                        }
                      }
                      return [...seen.values()];
                    }"""
                )

            # 课程列表在页面下方且可能懒加载, 轮询滚动直到出现课程链接
            raw_courses: list[dict[str, Any]] = []
            deadline = time.time() + 30
            last_error: Exception | None = None
            while time.time() < deadline:
                _ensure_not_login(page, "onlinestuh5")
                try:
                    for _ in range(3):
                        page.mouse.wheel(0, 1500)
                        page.wait_for_timeout(300)
                    raw_courses = read_courses() or []
                    last_error = None
                    if raw_courses:
                        break
                except Exception as exc:
                    last_error = exc
                page.wait_for_timeout(800)
            if last_error is not None and not raw_courses:
                raise ZhihuishuError(f"读取课程列表失败: {last_error}")
            courses: list[dict[str, Any]] = []
            for pos, item in enumerate(raw_courses or [], 1):
                course_id = str(item.get("courseId") or "")
                class_id = str(item.get("classId") or "")
                name = str(item.get("name") or "").strip()
                card_lines = [str(x).strip() for x in (item.get("cardText") or []) if str(x).strip()]
                extra = [
                    line for line in card_lines
                    if line != name
                    and not line.startswith("进度")
                    and line not in ("去学习", "去上课", "进入课程")
                    and "·" not in line
                ]
                teacher = extra[0] if extra else ""
                school = extra[1] if len(extra) > 1 else ""
                courses.append(
                    {
                        "index": pos,
                        "name": name,
                        "course_id": course_id,
                        "class_id": class_id,
                        "teacher": teacher,
                        "school": school,
                        "entry_url": f"{WEB_BASE}/singleCourse/knowledgeStudy/{course_id}/{class_id}",
                        "source_url": str(item.get("href") or ""),
                    }
                )
            if not courses:
                body = ""
                try:
                    body = page.inner_text("body")[:500]
                except Exception:
                    pass
                raise ZhihuishuError(
                    f"未能从 {ENTRY_URL} 发现课程列表, 当前 URL={page.url}, 页面片段: {body}"
                )
            return {
                "platform": "zhihuishu",
                "entry_url": ENTRY_URL,
                "fetched_at": datetime.now().isoformat(timespec="seconds"),
                "account": profile,
                "courses": courses,
            }
        finally:
            try:
                context.close()
            except Exception:
                pass
            try:
                browser.close()
            except Exception:
                pass


def select_courses(courses: list[dict[str, Any]], selector: str) -> list[dict[str, Any]]:
    """按 1-based 序号或名称/course_id 选择课程, 例如 '1' 或 '1,2'."""
    tokens = [token.strip() for token in re.split(r"[,，\s]+", str(selector or "")) if token.strip()]
    if not tokens:
        raise ZhihuishuError("必须通过 --course 指定课程, 例如 --course 1 或 --course 1,2")
    selected: list[dict[str, Any]] = []
    seen: set[str] = set()
    for token in tokens:
        matches: list[dict[str, Any]] = []
        if token.isdigit():
            idx = int(token)
            for course in courses:
                if int(course.get("index") or 0) == idx:
                    matches = [course]
                    break
            if not matches:
                valid = ", ".join(f"{c.get('index')}:{c.get('name')}" for c in courses)
                raise ZhihuishuError(f"课程序号 {idx} 不存在, 可选课程: {valid}")
        else:
            low = token.lower()
            for course in courses:
                if (
                    str(course.get("course_id") or "") == token
                    or str(course.get("class_id") or "") == token
                    or low in str(course.get("name") or "").lower()
                ):
                    matches.append(course)
            if not matches:
                raise ZhihuishuError(f"找不到匹配的课程: {token}")
            if len(matches) > 1:
                names = ", ".join(f"{c.get('index')}:{c.get('name')}" for c in matches)
                raise ZhihuishuError(f"课程关键字 {token} 匹配到多个课程: {names}, 请使用序号指定")
        course = matches[0]
        key = f"{course.get('course_id')}/{course.get('class_id')}"
        if key not in seen:
            seen.add(key)
            selected.append(course)
    return selected


def _extract_tasklist_data(responses: list[dict[str, Any]], last_len: int) -> tuple[list[dict[str, Any]], int]:
    if last_len <= 0 or last_len > len(responses):
        return [], len(responses)
    body = responses[last_len - 1].get("body") if isinstance(responses[last_len - 1], dict) else None
    data = body.get("data") if isinstance(body, dict) else None
    if not isinstance(data, list):
        return [], len(responses)
    return [item for item in data if isinstance(item, dict)], len(responses)


def _parse_cards(page) -> list[dict[str, Any]]:
    try:
        return page.evaluate(
            """() => [...document.querySelectorAll('.homework-test-content-item')].map((c, idx) => ({
              idx,
              title: ((c.querySelector('.title-text') || c.querySelector('.title') || c).innerText || '').trim(),
              status: ((c.querySelector('.status-actions') || {}).innerText || '').replace(/\\n+/g, ' ').trim(),
              text: (c.innerText || '').replace(/\\n+/g, ' | ').trim(),
            }))"""
        )
    except Exception:
        return []


def _click_card_capture_url(context, page, card_idx: int, timeout_ms: int = 7000) -> str:
    """点击任务卡打开详情弹窗, 捕获详情 URL 后关闭, 不执行任何答题操作."""
    try:
        card = page.locator(".homework-test-content-item").nth(card_idx)
        if card.count() == 0:
            return ""
        with context.expect_page(timeout=timeout_ms) as page_info:
            card.click(timeout=5000)
        detail = page_info.value
        try:
            detail.wait_for_load_state("domcontentloaded", timeout=15000)
        except Exception:
            pass
        url = detail.url or ""
        try:
            detail.close()
        except Exception:
            pass
        return url
    except Exception:
        # 有些卡片可能不弹出新标签, 或点击失败; 不影响发现流程
        return ""


def _is_done_status(status: str, tab: str) -> bool:
    if tab == "已完成":
        return True
    text = status or ""
    if "未提交" in text and "时间结束" not in text:
        return False
    if "已完成" in text or "已提交" in text:
        return True
    if "成绩" in text or re.search(r"已批改|待批改|等待批阅|已批阅", text):
        return True
    return False


def _is_expired_status(status: str) -> bool:
    text = status or ""
    return "时间结束" in text or "已过期" in text or "已截止" in text


def _is_supported_type(type_name: str, type_code: Any) -> bool:
    name = str(type_name or "")
    if any(k in name for k in UNSUPPORTED_TASK_TYPE_HINTS):
        return False
    if any(k in name for k in SUPPORTED_TASK_TYPE_HINTS):
        return True
    # 平台传统作业任务一般 taskType=1, 类型名可能叫 作业测试
    return str(type_code) == "1"


def _classify_detail_url(url: str, course_id: str, class_id: str) -> tuple[str, str]:
    """根据详情页 URL 判断任务类型, 并校验课程归属."""
    if not url:
        return "", "未获取到详情链接"
    if course_id and course_id not in url:
        return "", "详情链接缺少当前 course_id"
    if class_id and class_id not in url:
        return "", "详情链接缺少当前 class_id"
    if "/noSubjectExam/" in url:
        return "homework", ""
    if "/testDetail/" in url:
        return "exam", ""
    return "", "不支持的详情页类型"


def _pair_cards_with_api(
    cards: list[dict[str, Any]],
    api_items: list[dict[str, Any]],
) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """把 DOM 卡片与接口任务按标题配对, 标题重复时按顺序兜底."""
    used: set[int] = set()
    pairs: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for pos, card in enumerate(cards):
        title = str(card.get("title") or "").strip()
        matched_idx = None
        for idx, item in enumerate(api_items):
            if idx in used:
                continue
            if str(item.get("taskName") or "").strip() == title:
                matched_idx = idx
                break
        if matched_idx is None and pos < len(api_items) and pos not in used:
            matched_idx = pos
        api = api_items[matched_idx] if matched_idx is not None else {}
        if matched_idx is not None:
            used.add(matched_idx)
        pairs.append((card, api))
    return pairs


def _click_text_element(page, texts: tuple[str, ...], max_wait_ms: int = 8000) -> bool:
    """点击页面上文本精确匹配的可见元素, 例如 未完成/已完成."""
    deadline = max_wait_ms
    waited = 0
    while waited < deadline:
        clicked = page.evaluate(
            """(labels) => {
              const els = [...document.querySelectorAll('*')].filter(el => {
                const t = (el.innerText || '').trim();
                if (!labels.includes(t)) return false;
                if (el.children.length > 2) return false;
                const r = el.getBoundingClientRect();
                if (r.width <= 0 || r.height <= 0) return false;
                const s = window.getComputedStyle(el);
                return s.display !== 'none' && s.visibility !== 'hidden';
              });
              if (!els.length) return false;
              els[els.length - 1].click();
              return true;
            }""",
            list(texts),
        )
        if clicked:
            return True
        page.wait_for_timeout(250)
        waited += 250
    return False


def discover_tasks(
    course: dict[str, Any],
    state_file: str | Path | None = None,
    headed: bool = False,
    timeout_ms: int = 90000,
) -> dict[str, Any]:
    """进入指定课程的 任务·作业·考试 页面, 动态发现任务并生成课程级快照."""
    state = _state_file(state_file)
    course_id = str(course.get("course_id") or "")
    class_id = str(course.get("class_id") or "")
    entry_url = str(course.get("entry_url") or f"{WEB_BASE}/singleCourse/knowledgeStudy/{course_id}/{class_id}")

    with sync_playwright() as pw:
        browser, context = _new_browser_context(pw, state, headed=headed)
        try:
            page = context.new_page()
            tasklist_responses: list[dict[str, Any]] = []

            def on_response(resp) -> None:
                try:
                    if "taskList" in resp.url and resp.request.method == "POST":
                        tasklist_responses.append({"url": resp.url, "body": resp.json()})
                except Exception:
                    pass

            page.on("response", on_response)
            page.goto(entry_url, wait_until="domcontentloaded", timeout=timeout_ms)
            try:
                page.wait_for_selector(".tab-name", timeout=15000)
            except Exception:
                pass
            page.wait_for_timeout(1500)
            _ensure_not_login(page, "course")
            if course_id and course_id not in (page.url or ""):
                raise ZhihuishuError(f"课程页面不匹配: 期望 course_id={course_id}, 实际 URL={page.url}")

            # 点击 任务·作业·考试 入口. 页面刚 hydrate 时点击可能不生效, 最多重试 3 次.
            for _ in range(3):
                tab = page.locator(".tab-name", has_text="任务·作业·考试").first
                if tab.count() == 0:
                    page.wait_for_timeout(1000)
                    continue
                try:
                    tab.click(timeout=5000)
                except Exception:
                    try:
                        page.evaluate(
                            """() => {
                              const el = [...document.querySelectorAll('.tab-name')].find(x => (x.innerText || '').includes('任务'));
                              if (el) el.click();
                            }"""
                        )
                    except Exception:
                        pass
                waited = 0
                while waited < 8000:
                    if "taskAndExam" in (page.url or ""):
                        break
                    if page.locator(".task-type-list .task-type-item").count() > 0:
                        break
                    page.wait_for_timeout(500)
                    waited += 500
                if "taskAndExam" in (page.url or "") or page.locator(".task-type-list .task-type-item").count() > 0:
                    break
                page.wait_for_timeout(1000)

            # 等任务卡片渲染出来 (接口可能慢几秒)
            waited = 0
            while waited < 20000:
                if page.locator(".task-type-list .task-type-item").count() > 0:
                    break
                if "taskAndExam" in (page.url or "") and page.locator(".homework-test-content-item").count() > 0:
                    break
                page.wait_for_timeout(500)
                waited += 500
            page.wait_for_timeout(1000)

            task_page_url = page.url or ""
            map_uid = (parse_qs(urlparse(task_page_url).query).get("mapUid") or [""])[0]

            # 等待初始 taskList 响应
            waited = 0
            while waited < 30000 and not tasklist_responses:
                page.wait_for_timeout(250)
                waited += 250

            task_types = []
            for _ in range(20):
                task_types = page.evaluate(
                    """() => [...document.querySelectorAll('.task-type-list .task-type-item')].map(el => ({
                      name: ((el.querySelector('.task-name') || el).innerText || '').replace(/\\n+/g, ' ').trim(),
                      active: el.classList.contains('active'),
                    }))"""
                )
                if task_types:
                    break
                page.wait_for_timeout(500)
            if not task_types:
                # 没有 task-type 卡片时按默认作业类型处理
                task_types = [{"name": "作业", "active": True}]

            tasks: list[dict[str, Any]] = []
            seen_keys: set[str] = set()

            def wait_new_tasklist(before: int, timeout: int = 12000) -> tuple[list[dict[str, Any]], int]:
                waited_ms = 0
                while waited_ms < timeout:
                    if len(tasklist_responses) > before:
                        break
                    page.wait_for_timeout(250)
                    waited_ms += 250
                return _extract_tasklist_data(tasklist_responses, len(tasklist_responses))

            for ti, type_info in enumerate(task_types):
                type_name = str(type_info.get("name") or "").strip()
                type_locator = page.locator(".task-type-list .task-type-item").nth(ti)
                before = len(tasklist_responses)
                if type_locator.count() > 0:
                    try:
                        is_active = bool(type_locator.evaluate("el => el.classList.contains('active')"))
                        if not is_active or ti > 0:
                            type_locator.click(timeout=5000)
                    except Exception:
                        pass
                if len(tasklist_responses) == before and ti > 0:
                    page.wait_for_timeout(1000)
                if len(tasklist_responses) > before:
                    page.wait_for_timeout(800)
                api_items, _ = _extract_tasklist_data(tasklist_responses, len(tasklist_responses))
                cards = _parse_cards(page)
                type_code = api_items[0].get("taskType") if api_items else None
                supported_type = _is_supported_type(type_name, type_code)
                # 也可能任务类型名称为空, 用首条任务判断
                if not type_name and api_items:
                    type_name = "作业" if str(type_code) == "1" else f"taskType={type_code}"

                def collect_current(tab_name: str, allow_click: bool) -> None:
                    nonlocal tasks
                    current_cards = _parse_cards(page)
                    current_api, _ = _extract_tasklist_data(tasklist_responses, len(tasklist_responses))
                    pairs = _pair_cards_with_api(current_cards, current_api)
                    for card_pos, (card, api_item) in enumerate(pairs):
                        title = str(card.get("title") or api_item.get("taskName") or "").strip()
                        if not title:
                            continue
                        task_id = api_item.get("id") if api_item.get("id") is not None else f"{type_name}-{tab_name}-{len(tasks)+1}"
                        key = f"{type_name}|{task_id}|{tab_name}"
                        if key in seen_keys:
                            continue
                        seen_keys.add(key)
                        status_text = str(card.get("status") or "").strip()
                        expired = _is_expired_status(status_text)
                        done = tab_name == "已完成" or _is_done_status(status_text, tab_name)
                        actionable = (
                            allow_click
                            and tab_name == "未完成"
                            and supported_type
                            and not expired
                            and not done
                            and (
                                any(h in status_text for h in ACTION_HINTS)
                                or (bool(status_text) and "未提交" not in status_text and "未开始" not in status_text)
                            )
                        )
                        detail_url = ""
                        kind = "other"
                        skip_reason = ""
                        if actionable:
                            detail_url = _click_card_capture_url(context, page, card_pos)
                            kind, reason = _classify_detail_url(detail_url, course_id, class_id)
                            if not kind:
                                actionable = False
                                skip_reason = reason
                        else:
                            if not supported_type:
                                skip_reason = "暂不支持的任务类型"
                            elif tab_name == "已完成":
                                skip_reason = "已完成"
                            elif expired:
                                skip_reason = "已过期"
                            elif done:
                                skip_reason = "已完成"
                            elif tab_name == "未完成":
                                skip_reason = "当前不可操作"
                        record = {
                            "index": len(tasks) + 1,
                            "task_id": str(task_id),
                            "title": title,
                            "task_type": type_name or "作业",
                            "task_type_code": api_item.get("taskType", type_code),
                            "course_id": course_id,
                            "class_id": class_id,
                            "kind": kind if actionable else "other",
                            "tab": tab_name,
                            "status_text": status_text,
                            "start_time": api_item.get("startTime"),
                            "end_time": api_item.get("endTime"),
                            "latest_submit_time": api_item.get("latestSubmitTime"),
                            "exam_id": api_item.get("examId"),
                            "exam_test_id": api_item.get("examTestId"),
                            "exam_paper_id": api_item.get("examPaperId"),
                            "is_peer_review": bool(api_item.get("isPeerReview") or False),
                            "actionable": bool(actionable),
                            "skip_reason": skip_reason,
                            "detail_url": detail_url,
                        }
                        tasks.append(record)

                # 当前默认是 未完成 tab
                collect_current("未完成", allow_click=True)

                # 切到 已完成 收集任务, 不点击卡片
                before_done = len(tasklist_responses)
                if _click_text_element(page, ("已完成",)):
                    wait_new_tasklist(before_done, timeout=10000)
                    page.wait_for_timeout(1200)
                    collect_current("已完成", allow_click=False)
                # 切回 未完成, 保持状态干净
                before_todo = len(tasklist_responses)
                if _click_text_element(page, ("未完成",)):
                    wait_new_tasklist(before_todo, timeout=10000)
                    page.wait_for_timeout(800)

            unfinished = sum(1 for t in tasks if t.get("tab") == "未完成")
            done_count = sum(1 for t in tasks if t.get("tab") == "已完成")
            actionable_count = sum(1 for t in tasks if t.get("actionable"))
            snapshot = {
                "platform": "zhihuishu",
                "fetched_at": datetime.now().isoformat(timespec="seconds"),
                "course": {
                    "index": course.get("index"),
                    "name": course.get("name"),
                    "course_id": course_id,
                    "class_id": class_id,
                    "teacher": course.get("teacher") or "",
                    "school": course.get("school") or "",
                    "entry_url": entry_url,
                },
                "map_uid": map_uid,
                "task_page_url": task_page_url,
                "total": len(tasks),
                "unfinished": unfinished,
                "done": done_count,
                "actionable": actionable_count,
                "tasks": tasks,
            }
            return snapshot
        finally:
            try:
                context.close()
            except Exception:
                pass
            try:
                browser.close()
            except Exception:
                pass


def validate_task_scope(course: dict[str, Any], task: dict[str, Any]) -> bool:
    """校验任务属于当前选择课程, 防止串课."""
    if str(task.get("course_id") or "") != str(course.get("course_id") or ""):
        return False
    if str(task.get("class_id") or "") != str(course.get("class_id") or ""):
        return False
    url = str(task.get("detail_url") or "")
    course_id = str(course.get("course_id") or "")
    class_id = str(course.get("class_id") or "")
    if course_id and course_id not in url:
        return False
    if class_id and class_id not in url:
        return False
    return True
