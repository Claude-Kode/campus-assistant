"""U+ (EduPlus) 深层任务适配器 (PlatformTaskAdapter 实现).

U+ 走校园内网 aTrust 隧道, 列表数据复用 adapters/uplus/homework.py 的 API 封装,
浏览器交互核验使用持久化登录 profile (.auth/uplus).
"""

from __future__ import annotations

import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

from campus import settings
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

BASE = settings.url("uplus").rstrip("/")
COURSES_PAGE = BASE + "/course/student/group"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


def _uplus_module():
    from campus.adapters.uplus import homework as up

    return up


def _due_passed(due: str | None) -> bool:
    text = str(due or "").strip()
    if not text:
        return False
    for fmt, length in (("%Y-%m-%d %H:%M", 16), ("%Y-%m-%d", 10)):
        try:
            return datetime.strptime(text[:length], fmt) < datetime.now()
        except ValueError:
            continue
    return False


class UplusTaskAdapter:
    platform = "uplus"
    display_name = "U+"
    data_root = DATA_DIR / "tasks" / "uplus"
    runnable_kinds = ("homework",)

    def list_courses(self, ctx: TaskContext) -> CourseListResult:
        up = _uplus_module()
        try:
            rows = up.courses()
        except up.NeedsLogin as exc:
            raise TaskNeedsLogin(str(exc)) from exc
        except Exception as exc:
            raise TaskError(f"U+ 接口访问失败 (aTrust 隧道是否已连接?): {type(exc).__name__}: {exc}") from exc
        courses: list[CourseRef] = []
        for row in rows or []:
            cid = str(row.get("id") or "")
            if not cid:
                continue
            name = str(row.get("name") or "")
            courses.append(
                CourseRef(
                    platform=self.platform,
                    index=len(courses) + 1,
                    name=name,
                    course_id=cid,
                    class_id="",
                    teacher=str(row.get("creator") or ""),
                    entry_url=f"{BASE}/course/course/{cid}/xiaou",
                    extra={
                        "term": str(row.get("term") or ""),
                        "type": str(row.get("type") or ""),
                        "type_title": str(row.get("typeTitle") or ""),
                        "raw": {
                            k: row.get(k)
                            for k in ("id", "name", "term", "type", "typeTitle", "creator")
                        },
                    },
                )
            )
        return CourseListResult(
            platform=self.platform,
            entry_url=COURSES_PAGE,
            fetched_at=now_iso(),
            account={},
            courses=courses,
        )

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
                    if course.index == int(token) or course.course_id == token:
                        matches = [course]
                        break
                if not matches:
                    valid = ", ".join(f"{c.index}:{c.name}" for c in courses)
                    raise TaskError(f"课程序号 {token} 不存在, 可选课程: {valid}")
            else:
                low = token.lower()
                for course in courses:
                    if course.course_id == token or low in course.name.lower():
                        matches.append(course)
                if not matches:
                    raise TaskError(f"找不到匹配的课程: {token}")
                if len(matches) > 1:
                    names = ", ".join(f"{c.index}:{c.name}" for c in matches)
                    raise TaskError(f"课程关键字 {token} 匹配到多个课程: {names}, 请使用序号指定")
            course = matches[0]
            if course.course_id not in seen:
                seen.add(course.course_id)
                selected.append(course)
        return selected

    def list_tasks(self, ctx: TaskContext, course: CourseRef) -> TaskSnapshot:
        up = _uplus_module()
        course_dict = {"id": course.course_id, "name": course.name}
        try:
            raw_items = up.homeworks(course.course_id)
        except up.NeedsLogin as exc:
            raise TaskNeedsLogin(str(exc)) from exc
        except Exception as exc:
            raise TaskError(f"U+ 作业列表获取失败: {type(exc).__name__}: {exc}") from exc
        tasks: list[TaskRef] = []
        for item in raw_items or []:
            norm = up.normalize(item, course_dict)
            title = str(norm.get("title") or "").strip()
            if not title or title == "?":
                continue
            published_id = str(norm.get("published_id") or item.get("id") or "")
            due = norm.get("due")
            submitted = bool(norm.get("submitted"))
            delay_submit = int(norm.get("delay_submit") or 0)
            expired = bool(due) and _due_passed(str(due)) and not delay_submit
            actionable = (not submitted) and (not expired)
            if submitted:
                skip_reason = "已完成"
            elif expired:
                skip_reason = "已过期"
            elif not actionable:
                skip_reason = "不可执行"
            else:
                skip_reason = ""
            tasks.append(
                TaskRef(
                    platform=self.platform,
                    task_id=published_id,
                    index=len(tasks) + 1,
                    kind="homework",
                    title=title,
                    entry_url=str(norm.get("url") or ""),
                    actionable=actionable,
                    skip_reason=skip_reason,
                    course_id=course.course_id,
                    class_id="",
                    tab="已完成" if submitted else "未完成",
                    task_type="作业",
                    status_text="已提交" if submitted else ("已过期" if expired else "未提交"),
                    extra={
                        "published_id": norm.get("published_id"),
                        "homework_id": norm.get("homework_id"),
                        "due": due,
                        "end_time": norm.get("end_time"),
                        "delay_submit": delay_submit,
                        "score": norm.get("score"),
                        "question_count": norm.get("question_count"),
                    },
                )
            )
        return TaskSnapshot(
            platform=self.platform,
            fetched_at=now_iso(),
            course=course,
            tasks=tasks,
        )

    def validate_task_scope(self, course: CourseRef, task: TaskRef) -> bool:
        if str(task.course_id) != str(course.course_id):
            return False
        url = str(task.entry_url or "")
        if course.course_id and course.course_id not in url:
            return False
        return True

    def run_dir(self, course: CourseRef) -> Path:
        return self.data_root / str(course.course_id or course.key)

    def build_job(self, ctx: TaskContext, course: CourseRef, task: TaskRef, run_dir: Path) -> JobSpec:
        if task.kind != "homework":
            raise TaskError(f"U+ 不支持执行的任务类型: {task.kind}")
        homework_id = str(task.extra.get("homework_id") or "")
        cmd = [
            sys.executable,
            "-m",
            "campus.execute.uplus.homework_live",
            "--task-id",
            str(task.task_id or ""),
            "--title",
            str(task.title or ""),
            "--url",
            str(task.entry_url or ""),
            "--course-id",
            str(course.course_id or task.course_id or ""),
            "--run-dir",
            str(run_dir),
        ]
        if homework_id:
            cmd.extend(["--homework-id", homework_id])
        return JobSpec(
            task_id=task.task_id,
            index=task.index,
            kind=task.kind,
            title=task.title,
            cmd=cmd,
            env={"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
            run_dir=str(run_dir),
        )

    # ---------------------------------------------------------------- 交互核验

    def _launch(self, pw):
        profile = AUTH_DIR / "uplus"
        if not profile.exists():
            raise TaskNeedsLogin("没有 U+ 登录态, 先连接 aTrust 并跑 campus uplus login")
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(profile),
            headless=False,
            viewport={"width": 1440, "height": 1000},
            locale="zh-CN",
            user_agent=UA,
            args=["--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        return ctx, page

    def verify_interactive(self, ctx: TaskContext, timeout: float) -> dict[str, Any]:
        up = _uplus_module()
        deadline = time.time() + max(15.0, float(timeout))
        result: dict[str, Any] = {"platform": self.platform, "status": "timeout"}
        with sync_playwright() as pw:
            browser_ctx, page = self._launch(pw)
            try:
                try:
                    page.goto(COURSES_PAGE, wait_until="domcontentloaded", timeout=30_000)
                except Exception as exc:
                    raise TaskError(
                        f"U+ 页面打不开 (aTrust 隧道未连接?): {type(exc).__name__}: {exc}"
                    ) from exc
                page.wait_for_timeout(7000)
                if "/quc/login" in (page.url or ""):
                    raise TaskNeedsLogin("U+ 登录态失效, 请先跑 campus uplus login")
                print(
                    f"[{self.display_name}] 已打开科目选择页: {page.url}\n"
                    f"  请在浏览器窗口里点击一门课程, 脚本会自动进入作业列表并打开第一个可执行作业.",
                    flush=True,
                )
                selected_page = None
                course_id = ""
                while time.time() < deadline:
                    try:
                        pages = list(browser_ctx.pages)
                    except Exception:
                        pages = []
                    if not pages:
                        break
                    for p in pages:
                        try:
                            url = p.url or ""
                            if "/quc/login" in url:
                                continue
                            m = re.search(r"/course/course/([0-9a-fA-F]+)", url)
                            if m:
                                selected_page = p
                                course_id = m.group(1)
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
                    print(f"[{self.display_name}] 未检测到选择课程或窗口已关闭, 结束核验.", flush=True)
                    return result
                page = selected_page
                result["status"] = "course_selected"
                result["course_url"] = page.url
                result["course_id"] = course_id
                page.wait_for_timeout(2500)
                list_url = f"{BASE}/course/course/{course_id}/HomeworkPage"
                print(f"[{self.display_name}] 检测到进入课程: courseId={course_id}, 正在打开作业列表 ...", flush=True)
                page.goto(list_url, wait_until="domcontentloaded", timeout=30_000)
                page.wait_for_timeout(7000)
                # 优先用接口拿任务, 保证详情 URL 稳定; 同时尝试在页面上点击
                task_url = ""
                task_title = ""
                try:
                    raw_items = up.homeworks(course_id)
                    norm_items = [up.normalize(it, {"id": course_id, "name": ""}) for it in raw_items or []]
                    chosen = next((n for n in norm_items if not n.get("submitted")), norm_items[0] if norm_items else None)
                    if chosen:
                        task_title = str(chosen.get("title") or "")
                        task_url = str(chosen.get("url") or "")
                except Exception:
                    chosen = None
                clicked_url = ""
                clicked = page.evaluate(
                    """() => { const a = [...document.querySelectorAll('a[href*="workAnswer"], [onclick*="workAnswer"]')][0];
                         if (!a) return ''; a.click(); return a.href || 'clicked'; }"""
                )
                if clicked:
                    page.wait_for_timeout(6000)
                    clicked_url = page.url or ""
                detail_url = clicked_url if (clicked_url and "/course/" in clicked_url and "HomeworkPage" not in clicked_url) else ""
                if not detail_url and task_url:
                    page.goto(task_url, wait_until="domcontentloaded", timeout=30_000)
                    page.wait_for_timeout(8000)
                    detail_url = page.url or ""
                result["status"] = "opened" if (detail_url or task_url) else "list_only"
                result["detail_url"] = detail_url or page.url
                result["task_title"] = task_title
                print(
                    f"[{self.display_name}] 已进入作业列表并打开作业: {task_title or '(页面点击)'}\n"
                    f"  当前页面: {page.url}\n"
                    f"  请核验作业内容, 完成后关闭浏览器窗口 (或等待超时自动关闭).",
                    flush=True,
                )
                while time.time() < deadline:
                    try:
                        if not browser_ctx.pages:
                            break
                        if not any(not p.is_closed() for p in browser_ctx.pages):
                            break
                    except Exception:
                        break
                    time.sleep(0.5)
                return result
            finally:
                try:
                    browser_ctx.close()
                except Exception:
                    pass
