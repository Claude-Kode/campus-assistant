"""智慧树深层任务适配器 (PlatformTaskAdapter 实现)."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from campus.access.session import platform_state_path
from campus.config import DATA_DIR
from campus.execute.zhihuishu import adapter as zhs
from campus.execute.zhihuishu.adapter import (
    discover_courses,
    discover_tasks,
    select_courses,
    validate_task_scope,
)
from campus.task.contracts import (
    CourseListResult,
    CourseRef,
    JobSpec,
    TaskContext,
    TaskError,
    TaskRef,
    TaskSnapshot,
)


class ZhihuishuTaskAdapter:
    platform = "zhihuishu"
    display_name = "智慧树"
    data_root = DATA_DIR / "courses"
    runnable_kinds = ("exam", "homework")

    def _state_path(self, ctx: TaskContext) -> str:
        if ctx.state_file:
            return str(ctx.state_file)
        return str(platform_state_path("zhihuishu"))

    def list_courses(self, ctx: TaskContext) -> CourseListResult:
        data = discover_courses(state_file=ctx.state_file or None, headed=ctx.headed)
        return CourseListResult.from_dict(self.platform, data)

    def select_courses(self, courses: list[CourseRef], selector: str) -> list[CourseRef]:
        selected = select_courses([c.to_dict() for c in courses], selector)
        return [CourseRef.from_dict(self.platform, c) for c in selected]

    def list_tasks(self, ctx: TaskContext, course: CourseRef) -> TaskSnapshot:
        snapshot = discover_tasks(course.to_dict(), state_file=ctx.state_file or None, headed=ctx.headed)
        return TaskSnapshot.from_dict(self.platform, snapshot)

    def validate_task_scope(self, course: CourseRef, task: TaskRef) -> bool:
        return bool(validate_task_scope(course.to_dict(), task.to_dict()))

    def run_dir(self, course: CourseRef) -> Path:
        key = f"{course.course_id}_{course.class_id}"
        return self.data_root / key

    def build_job(self, ctx: TaskContext, course: CourseRef, task: TaskRef, run_dir: Path) -> JobSpec:
        account = ctx.account or {}
        state = self._state_path(ctx)
        env = {
            "PYTHONUTF8": "1",
            "PYTHONIOENCODING": "utf-8",
            "ZHS_STUDENT_NAME": str(account.get("name") or ""),
            "ZHS_STUDENT_NO": str(account.get("student_no") or ""),
            "ZHS_CLASS_NAME": str(account.get("class_name") or ""),
            "ZHS_RUN_DIR": str(run_dir),
        }
        if task.kind == "exam":
            cmd = [
                sys.executable,
                "-m",
                "campus.execute.zhihuishu.exam_live",
                "--detail-url",
                str(task.entry_url or ""),
                "--task-id",
                task.task_id,
                "--run-dir",
                str(run_dir),
                "--state",
                state,
            ]
        elif task.kind == "homework":
            cmd = [
                sys.executable,
                "-m",
                "campus.execute.zhihuishu.homework_live",
                "--task-id",
                task.task_id,
                "--url",
                str(task.entry_url or ""),
                "--title",
                str(task.title or ""),
                "--run-dir",
                str(run_dir),
                "--state",
                state,
            ]
        else:
            raise TaskError(f"智慧树不支持执行任务类型: {task.kind}")
        return JobSpec(
            task_id=task.task_id,
            index=task.index,
            kind=task.kind,
            title=task.title,
            cmd=cmd,
            env=env,
            run_dir=str(run_dir),
        )

    def verify_interactive(self, ctx: TaskContext, timeout: float) -> dict[str, Any]:
        import re
        import time

        from playwright.sync_api import sync_playwright

        deadline = time.time() + max(15.0, float(timeout))
        result: dict[str, Any] = {"platform": self.platform, "status": "timeout"}
        state = Path(self._state_path(ctx))
        if not state.exists():
            raise zhs.ZhihuishuNeedsLogin(f"没有智慧树登录态: {state}\n请先运行: uv run campus zhs login")
        with sync_playwright() as pw:
            browser, context = zhs._new_browser_context(pw, state, headed=True)
            try:
                page = context.new_page()
                page.goto(zhs.ENTRY_URL, wait_until="domcontentloaded", timeout=60_000)
                page.wait_for_timeout(4000)
                zhs._ensure_not_login(page, "onlinestuh5")
                print(
                    f"[{self.display_name}] 已打开科目选择页: {page.url}\n"
                    f"  请在浏览器窗口里点击一门课程, 脚本会自动进入'任务·作业·考试'并点开第一个可执行任务.",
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
                            if "/singleCourse/" in (p.url or ""):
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
                    print(f"[{self.display_name}] 未检测到选择课程或窗口已关闭, 结束核验.", flush=True)
                    return result
                page = selected_page
                result["status"] = "course_selected"
                result["course_url"] = page.url
                page.wait_for_timeout(2500)
                print(f"[{self.display_name}] 检测到进入课程页: {page.url}, 正在打开任务·作业·考试 ...", flush=True)
                # 点击 任务·作业·考试 tab (复用旧发现逻辑的重试方式)
                for _ in range(8):
                    try:
                        tab = page.locator(".tab-name", has_text="任务·作业·考试").first
                        if tab.count() > 0:
                            try:
                                tab.click(timeout=4000)
                            except Exception:
                                page.evaluate(
                                    """() => { const el = [...document.querySelectorAll('.tab-name')].find(x => (x.innerText || '').includes('任务'));
                                         if (el) el.click(); }"""
                                )
                    except Exception:
                        pass
                    if "taskAndExam" in (page.url or "") or page.locator(".homework-test-content-item").count() > 0:
                        break
                    page.wait_for_timeout(1000)
                # 等任务卡片渲染
                waited = 0
                while waited < 20_000 and page.locator(".homework-test-content-item").count() == 0:
                    page.wait_for_timeout(500)
                    waited += 500
                page.wait_for_timeout(800)
                cards = page.evaluate(
                    """() => [...document.querySelectorAll('.homework-test-content-item')].map((c, idx) => ({
                         idx,
                         title: ((c.querySelector('.title-text') || c.querySelector('.title') || c).innerText || '').trim(),
                         status: ((c.querySelector('.status-actions') || {}).innerText || '').replace(/\\n+/g, ' ').trim(),
                         text: (c.innerText || '').replace(/\\n+/g, ' | ').trim(),
                       }))"""
                )
                result["rows"] = len(cards)
                if not cards:
                    result["status"] = "no_homework"
                    print(f"[{self.display_name}] 未在页面上找到任务卡片, 窗口保留供核验: {page.url}", flush=True)
                else:
                    action_hints = ("去补交", "去完成", "去提交", "去作答", "开始", "继续", "提交作业", "重新作答")
                    chosen_pos = None
                    for c in cards:
                        status = str(c.get("status") or "")
                        if any(h in status for h in action_hints) or (status and "已完成" not in status and "已提交" not in status and "未开始" not in status):
                            chosen_pos = int(c["idx"])
                            break
                    if chosen_pos is None:
                        chosen_pos = 0
                    chosen = cards[chosen_pos]
                    detail_page = None
                    try:
                        card = page.locator(".homework-test-content-item").nth(chosen_pos)
                        with context.expect_page(timeout=8000) as page_info:
                            card.click(timeout=5000)
                        detail_page = page_info.value
                    except Exception:
                        # 可能不是弹新标签
                        try:
                            if len(context.pages) > 1:
                                detail_page = context.pages[-1]
                        except Exception:
                            detail_page = None
                    if detail_page is not None:
                        try:
                            detail_page.wait_for_load_state("domcontentloaded", timeout=15_000)
                        except Exception:
                            pass
                        detail_page.wait_for_timeout(2500)
                        result["task_title"] = str(chosen.get("title") or "")
                        result["detail_url"] = detail_page.url
                        result["status"] = "opened"
                        try:
                            detail_page.bring_to_front()
                        except Exception:
                            pass
                        # 只保留具体任务详情页, 关闭课程任务页, 方便核验后直接关窗结束
                        if detail_page is not page:
                            try:
                                page.close()
                            except Exception:
                                pass
                        print(
                            f"[{self.display_name}] 已点开任务: {chosen.get('title')} ({chosen.get('status')})\n"
                            f"  当前页面: {detail_page.url}\n"
                            f"  请核验作业/试卷内容, 完成后关闭浏览器窗口 (或等待超时自动关闭).",
                            flush=True,
                        )
                    else:
                        result["status"] = "card_click_failed"
                        print(f"[{self.display_name}] 点击任务卡片未打开详情页, 窗口保留供核验: {page.url}", flush=True)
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
