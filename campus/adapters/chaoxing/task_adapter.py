"""学习通深层任务适配器 (PlatformTaskAdapter 实现).

流程:
    我学的课 (courses/study) -> 点击科目进入课程主页 (studentcourse)
    -> 点击"作业"进入 getAllWork 列表 -> 点击具体作业进入 doHomeWorkNew 详情页.
"""

from __future__ import annotations

import re
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from playwright.sync_api import sync_playwright

from campus import settings
from campus.access.session import platform_state_path
from campus.config import AUTH_DIR, DATA_DIR
from campus.task.contracts import (
    CourseListResult,
    CourseRef,
    JobSpec,
    TaskContext,
    TaskError,
    TaskNeedsLogin,
    TaskRef,
    TaskSnapshot,
    now_iso,
)

COURSES = settings.url("chaoxing_courses")
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


def _due_passed(due: str) -> bool:
    text = str(due or "").strip()
    if not text:
        return False
    for fmt, length in (("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
        try:
            return datetime.strptime(text[:length], fmt) < datetime.now()
        except ValueError:
            continue
    return False


class ChaoxingTaskAdapter:
    platform = "chaoxing"
    display_name = "学习通"
    data_root = DATA_DIR / "tasks" / "chaoxing"
    runnable_kinds = ("homework",)

    def _state_path(self, ctx: TaskContext) -> Path:
        if ctx.state_file:
            return Path(ctx.state_file)
        if platform_state_path("chaoxing").exists():
            return platform_state_path("chaoxing")
        return AUTH_DIR / "chaoxing" / "state.json"

    def _open_context(self, pw, ctx: TaskContext, headed: bool | None = None):
        state = self._state_path(ctx)
        if not state.exists():
            raise TaskNeedsLogin("没有学习通登录态, 先跑 campus cx login")
        browser = pw.chromium.launch(headless=not (ctx.headed if headed is None else headed))
        context = browser.new_context(
            storage_state=str(state),
            viewport={"width": 1440, "height": 950},
            locale="zh-CN",
            user_agent=UA,
        )
        return browser, context

    def _check_login(self, page) -> None:
        url = page.url or ""
        if "passport" in url or "/login" in url:
            raise TaskNeedsLogin("学习通登录态失效, 先跑 campus cx login")
        try:
            if page.locator("#pwd").count() > 0:
                raise TaskNeedsLogin("学习通登录态失效, 先跑 campus cx login")
        except TaskNeedsLogin:
            raise
        except Exception:
            pass

    def _extract_courses(self, page) -> list[CourseRef]:
        rows = page.evaluate(
            """() => [...document.querySelectorAll('a[href*="stucoursemiddle"]')].map(a => {
                 const m = (a.href || '').match(/courseid=(\\d+)/);
                 const cm = (a.href || '').match(/clazzid=(\\d+)/);
                 const text = (a.innerText || '').trim().replace(/\\s+/g, ' ');
                 const card = a.closest('li, .course, [class*=course]');
                 return {name: text, course_id: m ? m[1] : '', class_id: cm ? cm[1] : '',
                         href: a.href || '', card: (card ? card.innerText : '').replace(/\\s+/g, ' ').trim().slice(0, 160)};
               }).filter(x => x.name && x.course_id)"""
        )
        courses: list[CourseRef] = []
        seen: set[tuple[str, str]] = set()
        for row in rows:
            cid = str(row.get("course_id") or "")
            clazz = str(row.get("class_id") or "")
            key = (cid, clazz)
            if key in seen:
                continue
            seen.add(key)
            courses.append(
                CourseRef(
                    platform=self.platform,
                    index=len(courses) + 1,
                    name=str(row.get("name") or ""),
                    course_id=cid,
                    class_id=clazz,
                    entry_url=str(row.get("href") or ""),
                    extra={"card_text": str(row.get("card") or "")},
                )
            )
        return courses

    def list_courses(self, ctx: TaskContext) -> CourseListResult:
        with sync_playwright() as pw:
            browser, context = self._open_context(pw, ctx)
            try:
                page = context.new_page()
                page.goto(COURSES, wait_until="domcontentloaded", timeout=60_000)
                page.wait_for_timeout(7000)
                self._check_login(page)
                courses = self._extract_courses(page)
                if not courses:
                    body = ""
                    try:
                        body = page.inner_text("body")[:200]
                    except Exception:
                        pass
                    raise TaskError(f"学习通未发现课程, 当前 URL={page.url}, 页面片段: {body}")
                return CourseListResult(
                    platform=self.platform,
                    entry_url=COURSES,
                    fetched_at=now_iso(),
                    account={},
                    courses=courses,
                )
            finally:
                try:
                    browser.close()
                except Exception:
                    pass

    def select_courses(self, courses: list[CourseRef], selector: str) -> list[CourseRef]:
        tokens = [t.strip() for t in selector.replace("，", ",").replace(" ", ",").split(",") if t.strip()]
        if not tokens:
            raise TaskError("必须通过 --course 指定课程, 例如 --course 1 或 --course 1,2")
        selected: list[CourseRef] = []
        seen: set[str] = set()
        for token in tokens:
            matches: list[CourseRef] = []
            if token.isdigit():
                for course in courses:
                    if course.index == int(token) or course.course_id == token or course.class_id == token:
                        matches = [course]
                        break
                if not matches:
                    valid = ", ".join(f"{c.index}:{c.name}" for c in courses)
                    raise TaskError(f"课程序号 {token} 不存在, 可选课程: {valid}")
            else:
                low = token.lower()
                for course in courses:
                    if course.course_id == token or course.class_id == token or low in course.name.lower():
                        matches.append(course)
                if not matches:
                    raise TaskError(f"找不到匹配的课程: {token}")
                if len(matches) > 1:
                    names = ", ".join(f"{c.index}:{c.name}" for c in matches)
                    raise TaskError(f"课程关键字 {token} 匹配到多个课程: {names}, 请使用序号指定")
            course = matches[0]
            if course.key not in seen:
                seen.add(course.key)
                selected.append(course)
        return selected

    def _click_homework_nav(self, page) -> bool:
        return bool(
            page.evaluate(
                """() => { const els = [...document.querySelectorAll('a')].filter(a => {
                     const t = (a.innerText || '').trim();
                     return t === '作业' && ((a.getAttribute('onclick') || '').includes('rmWorkDot') || (a.getAttribute('href') || '').includes('javascript'));
                   });
                   if (!els.length) return false; els[0].click(); return true; }"""
            )
        )

    def _read_work_items(self, page) -> list[dict[str, Any]]:
        return page.evaluate(
            """() => [...document.querySelectorAll('li.lookLi')].map(li => {
                 const titleA = li.querySelector('.titTxt a.inspectTask') || li.querySelector('a.inspectTask');
                 const operA = li.querySelector('.titOper a.inspectTask');
                 const txt = li.innerText || '';
                 const spans = [...li.querySelectorAll('.titTxt > span')].map(s => (s.innerText || '').replace(/\\s+/g, ' ').trim());
                 const startM = txt.match(/开始时间[:：]\\s*([0-9:\\- ]+)/);
                 const dueM = txt.match(/截止时间[:：]\\s*([0-9:\\- ]+)/);
                 const status = (li.querySelector('.titTxt strong')?.innerText || '').trim();
                 return {
                   title: (titleA ? (titleA.getAttribute('title') || titleA.innerText || '') : '').trim(),
                   work_id: (titleA ? titleA.getAttribute('data') : '') || (operA ? operA.getAttribute('data') : '') || '',
                   answer_id: (titleA ? titleA.getAttribute('data2') : '') || (operA ? operA.getAttribute('data2') : '') || '',
                   redo: (titleA ? titleA.getAttribute('data3') : '') || (operA ? operA.getAttribute('data3') : '') || '',
                   start: startM ? startM[1].trim() : '',
                   due: dueM ? dueM[1].trim() : '',
                   status: status,
                   action_text: (operA ? operA.innerText : '').trim(),
                   spans: spans,
                 };
               }).filter(x => x.title || x.work_id)"""
        )

    def list_tasks(self, ctx: TaskContext, course: CourseRef) -> TaskSnapshot:
        entry = course.entry_url
        if not entry:
            raise TaskError(f"学习通课程缺少入口链接: {course.name}")
        with sync_playwright() as pw:
            browser, context = self._open_context(pw, ctx)
            try:
                page = context.new_page()
                page.goto(entry, wait_until="domcontentloaded", timeout=60_000)
                page.wait_for_timeout(6500)
                self._check_login(page)
                if not self._click_homework_nav(page):
                    raise TaskError(f"学习通课程页未找到作业入口: {course.name} (URL={page.url})")
                try:
                    page.wait_for_url(re.compile(r"getAllWork|evaluation"), timeout=15_000)
                except Exception:
                    page.wait_for_timeout(2500)
                page.wait_for_timeout(3000)
                self._check_login(page)
                items = self._read_work_items(page)
                list_url = page.url
                parsed = urlparse(list_url)
                params = {k: v[0] for k, v in parse_qs(parsed.query).items() if v}
                base = f"{parsed.scheme}://{parsed.netloc}/mooc-ans/work/doHomeWorkNew"
            finally:
                try:
                    browser.close()
                except Exception:
                    pass

        tasks: list[TaskRef] = []
        for row in items:
            title = str(row.get("title") or "").strip()
            if not title:
                continue
            work_id = str(row.get("work_id") or "")
            status_text = str(row.get("status") or "").strip()
            due = str(row.get("due") or "").strip()
            action_text = str(row.get("action_text") or "").strip()
            done = any(w in status_text for w in ("已完成", "已提交", "已批阅", "待批改"))
            expired = any(w in status_text for w in ("已过期", "已截止", "已结束")) or (
                bool(due) and _due_passed(due) and not done
            )
            actionable = (not done) and (not expired) and "未开始" not in status_text
            if done:
                skip_reason = "已完成"
            elif expired:
                skip_reason = "已过期"
            elif not actionable:
                skip_reason = "当前不可操作"
            else:
                skip_reason = ""
            detail_url = (
                f"{base}?courseId={params.get('courseId', course.course_id)}"
                f"&classId={params.get('classId', course.class_id)}"
                f"&workId={work_id}&workAnswerId={row.get('answer_id') or ''}"
                f"&isdisplaytable=2&mooc=1&enc={params.get('enc', '')}"
                f"&workSystem=0&cpi={params.get('cpi', '')}&openc={params.get('openc', '')}&standardEnc="
            )
            tasks.append(
                TaskRef(
                    platform=self.platform,
                    task_id=work_id,
                    index=len(tasks) + 1,
                    kind="homework",
                    title=title,
                    entry_url=detail_url,
                    actionable=actionable,
                    skip_reason=skip_reason,
                    course_id=course.course_id,
                    class_id=course.class_id,
                    tab="已完成" if done else "未完成",
                    task_type="作业",
                    status_text=status_text or ("未提交" if not done else "已完成"),
                    extra={
                        "start_time": str(row.get("start") or ""),
                        "due": due or None,
                        "work_answer_id": str(row.get("answer_id") or ""),
                        "redo": str(row.get("redo") or ""),
                        "action_text": action_text,
                        "list_url": list_url,
                    },
                )
            )
        return TaskSnapshot(
            platform=self.platform,
            fetched_at=now_iso(),
            course=course,
            tasks=tasks,
            extra={"list_url": list_url},
        )

    def validate_task_scope(self, course: CourseRef, task: TaskRef) -> bool:
        return (
            str(task.course_id) == str(course.course_id)
            and (not course.class_id or str(task.class_id) == str(course.class_id))
        )

    def run_dir(self, course: CourseRef) -> Path:
        return self.data_root / f"{course.course_id}_{course.class_id}"

    def build_job(self, ctx: TaskContext, course: CourseRef, task: TaskRef, run_dir: Path) -> JobSpec:
        raise TaskError("学习通深层执行尚未接入, 当前支持 courses / tasks / verify")

    # ---------------------------------------------------------------- 交互核验

    def verify_interactive(self, ctx: TaskContext, timeout: float) -> dict[str, Any]:
        deadline = time.time() + max(10.0, float(timeout))
        result: dict[str, Any] = {"platform": self.platform, "status": "timeout"}
        with sync_playwright() as pw:
            browser, context = self._open_context(pw, ctx, headed=True)
            try:
                page = context.new_page()
                page.goto(COURSES, wait_until="domcontentloaded", timeout=60_000)
                page.wait_for_timeout(6000)
                self._check_login(page)
                print(
                    f"[{self.display_name}] 已打开科目选择页: {page.url}\n"
                    f"  请在浏览器窗口里点击一门科目, 脚本会自动点开'作业'并打开第一个可执行作业.",
                    flush=True,
                )
                selected_page = None
                while time.time() < deadline:
                    try:
                        pages = list(context.pages)
                    except Exception:
                        pages = []
                    if not pages:
                        break
                    for p in pages:
                        try:
                            url = p.url or ""
                            if "studentcourse" in url or "/mycourse/" in url:
                                selected_page = p
                                break
                        except Exception:
                            continue
                    if selected_page is not None:
                        break
                    try:
                        page.wait_for_timeout(400)
                    except Exception:
                        break
                if selected_page is None:
                    print(f"[{self.display_name}] 未检测到选择科目或窗口已关闭, 结束核验.", flush=True)
                    return result
                page = selected_page
                result["status"] = "course_selected"
                result["course_url"] = page.url
                page.wait_for_timeout(4500)
                print(f"[{self.display_name}] 检测到进入课程页: {page.url}, 正在打开作业列表 ...", flush=True)
                for _ in range(12):
                    try:
                        if "getAllWork" in (page.url or "") or "evaluation" in (page.url or ""):
                            break
                        if self._click_homework_nav(page):
                            page.wait_for_timeout(1200)
                            if "getAllWork" in (page.url or ""):
                                break
                    except Exception:
                        pass
                    page.wait_for_timeout(800)
                try:
                    page.wait_for_url(re.compile(r"getAllWork|evaluation"), timeout=5000)
                except Exception:
                    page.wait_for_timeout(2500)
                page.wait_for_timeout(2500)
                items = self._read_work_items(page)
                result["rows"] = len(items)
                if not items:
                    result["status"] = "no_homework"
                    print(f"[{self.display_name}] 该科目没有作业, 窗口保留供核验: {page.url}", flush=True)
                else:
                    chosen = None
                    for row in items:
                        status_text = str(row.get("status") or "")
                        due = str(row.get("due") or "")
                        done = any(w in status_text for w in ("已完成", "已提交", "已批阅", "待批改"))
                        expired = any(w in status_text for w in ("已过期", "已截止", "已结束")) or (bool(due) and _due_passed(due) and not done)
                        if (not done) and (not expired) and "未开始" not in status_text:
                            chosen = row
                            break
                    if chosen is None:
                        chosen = items[0]
                    work_id = str(chosen.get("work_id") or "")
                    clicked = page.evaluate(
                        """(wid) => { const a = [...document.querySelectorAll('a.inspectTask')]
                             .find(x => (x.getAttribute('data') || '') === wid);
                             if (!a) return false; a.click(); return true; }""",
                        work_id,
                    )
                    if clicked:
                        try:
                            page.wait_for_url(re.compile(r"doHomeWork|doWork|workInfo"), timeout=15_000)
                        except Exception:
                            page.wait_for_timeout(3000)
                    page.wait_for_timeout(2500)
                    result["status"] = "opened"
                    result["task_id"] = work_id
                    result["task_title"] = str(chosen.get("title") or "")
                    result["detail_url"] = page.url
                    print(
                        f"[{self.display_name}] 已点开作业: [{work_id}] {chosen.get('title')}\n"
                        f"  当前页面: {page.url}\n"
                        f"  请核验作业内容, 完成后关闭浏览器窗口 (或等待超时自动关闭).",
                        flush=True,
                    )
                while time.time() < deadline:
                    try:
                        if not context.pages:
                            break
                        if not any(not p.is_closed() for p in context.pages):
                            break
                    except Exception:
                        break
                    time.sleep(0.5)
                return result
            finally:
                try:
                    browser.close()
                except Exception:
                    pass
