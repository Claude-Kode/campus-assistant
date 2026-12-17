"""对分易深层任务适配器 (PlatformTaskAdapter 实现).

流程:
    课程中心 CenterStudent.aspx -> 点击科目进入 CourseStudent.aspx
    -> 点击"作业"进入 StudentHomeWork.aspx -> 点击具体作业按钮进入提交/详情页.
"""

from __future__ import annotations

import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from playwright.sync_api import sync_playwright

from campus import settings
from campus.config import DATA_DIR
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

CENTER = settings.url("duifene_center")
DETAIL_ENDPOINT = settings.url("duifene").rstrip("/") + "/_HomeWork/PC/StudentSubmitHW.aspx"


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


class DuifeneTaskAdapter:
    platform = "duifene"
    display_name = "对分易"
    data_root = DATA_DIR / "tasks" / "duifene"
    runnable_kinds = ("homework",)

    # ---------------------------------------------------------------- 浏览器基础

    def _tasks_module(self):
        from campus.adapters.duifene import tasks as dfn_tasks

        return dfn_tasks

    def _launch(self, pw, headed: bool):
        dfn_tasks = self._tasks_module()
        if not dfn_tasks.PROFILE.exists():
            raise TaskNeedsLogin("没有对分易登录态, 先跑 campus dfn login")
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(dfn_tasks.PROFILE),
            headless=not headed,
            viewport={"width": 1440, "height": 950},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            user_agent=dfn_tasks.UA,
            args=["--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        return ctx, page

    def _ensure_center(self, page) -> None:
        dfn_tasks = self._tasks_module()
        page.goto(CENTER, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(3500)
        if not dfn_tasks._logged_in(page):
            if not dfn_tasks._login(page):
                raise TaskNeedsLogin("对分易登录失败, 先跑 campus dfn login")
            page.goto(CENTER, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_timeout(3000)

    def _read_courses(self, page) -> list[dict[str, Any]]:
        return page.evaluate(
            """() => [...document.querySelectorAll('.nameOut')].map(n => {
                 const root = n.closest('.module') || n.parentElement;
                 const mod = root ? root.querySelector('.module') : null;
                 const id = (mod && mod.dataset.id) || (n.dataset && n.dataset.courseid) || '';
                 const name = (n.innerText || '').trim();
                 const card = n.closest('[data-status]') || n.parentElement;
                 const cardText = (card ? card.innerText : '').split('\\n').map(s => s.trim()).filter(Boolean);
                 return {name, id, cardText};
               }).filter(x => x.id)"""
        )

    def _enter_course(self, page, course_id: str) -> bool:
        ok = page.evaluate(
            """(cid) => { const mod = document.querySelector('.module[data-id="' + cid + '"]');
                 if (!mod) return false; const el = mod.querySelector('.nameOut, .nameIn') || mod;
                 el.click(); return true; }""",
            course_id,
        )
        if not ok:
            return False
        page.wait_for_timeout(3200)
        return "CourseStudent" in (page.url or "")

    def _open_homework_list(self, page) -> bool:
        clicked = page.evaluate(
            """() => { const els = [...document.querySelectorAll('[onclick*=EnterModule], .divBlock')]
                 .filter(e => (e.innerText || '').trim() === '作业');
                 if (!els.length) return false; els[0].click(); return true; }"""
        )
        if not clicked:
            return False
        page.wait_for_timeout(3500)
        return "StudentHomeWork" in (page.url or "")

    def _read_rows(self, page) -> list[dict[str, Any]]:
        return page.evaluate(
            """() => [...document.querySelectorAll('#mainBody tr[data-hwid], tr[data-hwid]')].map(tr => ({
                 id: tr.dataset.hwid || '',
                 title: (tr.querySelector('.hwName')?.innerText || '').trim(),
                 types: [...tr.querySelectorAll('.hwType > div')].map(d => (d.innerText || '').trim()),
                 due: tr.dataset.enddate || '',
                 post_time: tr.dataset.posttime || '',
                 submitted: tr.dataset.issubmit === '1',
                 overdue: tr.dataset.overdue === '1',
                 late_ok: tr.dataset.overdue === '0',
                 tclasid: tr.dataset.tclasid || '',
                 typeid: tr.dataset.typeid || '',
                 status: tr.dataset.status || '',
                 btn: (tr.querySelector('button[onclick*=Action]')?.innerText || '').trim(),
               }))"""
        )

    # ---------------------------------------------------------------- 契约实现

    def list_courses(self, ctx: TaskContext) -> CourseListResult:
        with sync_playwright() as pw:
            browser_ctx, page = self._launch(pw, ctx.headed)
            try:
                self._ensure_center(page)
                rows = self._read_courses(page)
                seen: set[str] = set()
                courses: list[CourseRef] = []
                for row in rows:
                    cid = str(row.get("id") or "")
                    if not cid or cid in seen:
                        continue
                    seen.add(cid)
                    name = str(row.get("name") or "").strip()
                    courses.append(
                        CourseRef(
                            platform=self.platform,
                            index=len(courses) + 1,
                            name=name,
                            course_id=cid,
                            entry_url=CENTER,
                        )
                    )
                body = ""
                try:
                    body = page.inner_text("body")[:200]
                except Exception:
                    pass
                account: dict[str, Any] = {}
                if "欢迎您" in body:
                    # 欢迎您，XXX 同学
                    frag = body.split("欢迎您", 1)[1].split("同学", 1)[0].strip("，, ")
                    if frag:
                        account["name"] = frag
                return CourseListResult(
                    platform=self.platform,
                    entry_url=CENTER,
                    fetched_at=now_iso(),
                    account=account,
                    courses=courses,
                )
            finally:
                try:
                    browser_ctx.close()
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
        with sync_playwright() as pw:
            browser_ctx, page = self._launch(pw, ctx.headed)
            try:
                self._ensure_center(page)
                if not self._enter_course(page, course.course_id):
                    raise TaskError(f"对分易进入课程失败: {course.name} (courseId={course.course_id})")
                if not self._open_homework_list(page):
                    raise TaskError(f"对分易进入作业列表失败: {course.name}")
                rows = self._read_rows(page)
            finally:
                try:
                    browser_ctx.close()
                except Exception:
                    pass
        tasks: list[TaskRef] = []
        for pos, row in enumerate(rows, 1):
            title = str(row.get("title") or "").strip()
            if not title:
                continue
            submitted = bool(row.get("submitted"))
            late_ok = bool(row.get("late_ok"))
            due = str(row.get("due") or "")
            expired = bool(row.get("overdue")) and _due_passed(due)
            actionable = (not submitted) and (late_ok or not expired)
            if submitted:
                skip_reason = "已完成"
            elif expired:
                skip_reason = "已过期"
            elif not actionable:
                skip_reason = "不可执行"
            else:
                skip_reason = ""
            status_text = "已提交" if submitted else ("已过期" if expired else "未提交")
            tasks.append(
                TaskRef(
                    platform=self.platform,
                    task_id=str(row.get("id") or ""),
                    index=len(tasks) + 1,
                    kind="homework",
                    title=title,
                    entry_url=DETAIL_ENDPOINT,
                    actionable=actionable,
                    skip_reason=skip_reason,
                    course_id=course.course_id,
                    class_id="",
                    tab="已完成" if submitted else "未完成",
                    task_type="作业",
                    status_text=status_text,
                    extra={
                        "due": due or None,
                        "post_time": str(row.get("post_time") or ""),
                        "hw_types": row.get("types") or [],
                        "tclasid": str(row.get("tclasid") or ""),
                        "type_id": str(row.get("typeid") or ""),
                        "status_code": str(row.get("status") or ""),
                        "overdue_flag": bool(row.get("overdue")),
                        "late_ok": late_ok,
                        "action_text": str(row.get("btn") or ""),
                        "detail_via": "post_from_list",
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
        return bool(course.course_id) and str(task.course_id) == str(course.course_id)

    def run_dir(self, course: CourseRef) -> Path:
        return self.data_root / (course.course_id or course.key)

    def build_job(self, ctx: TaskContext, course: CourseRef, task: TaskRef, run_dir: Path) -> JobSpec:
        raise TaskError("对分易深层执行尚未接入, 当前支持 courses / tasks / verify")

    # ---------------------------------------------------------------- 交互核验

    def verify_interactive(self, ctx: TaskContext, timeout: float) -> dict[str, Any]:
        deadline = time.time() + max(10.0, float(timeout))
        result: dict[str, Any] = {"platform": self.platform, "status": "timeout"}
        with sync_playwright() as pw:
            browser_ctx, page = self._launch(pw, True)
            try:
                self._ensure_center(page)
                print(
                    f"[{self.display_name}] 已打开科目选择页: {page.url}\n"
                    f"  请在浏览器窗口里点击一门科目, 脚本会自动点开'作业'并打开第一个可执行作业.",
                    flush=True,
                )
                selected_page = None
                while time.time() < deadline:
                    try:
                        pages = list(browser_ctx.pages)
                    except Exception:
                        pages = []
                    if not pages:
                        break
                    for p in pages:
                        try:
                            if "CourseStudent" in (p.url or "") or "StudentHomeWork" in (p.url or ""):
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
                if "StudentHomeWork" not in (page.url or ""):
                    print(f"[{self.display_name}] 检测到进入科目页: {page.url}, 正在打开作业列表 ...", flush=True)
                    if not self._open_homework_list(page):
                        # 可能是用户点了课程但页面结构不同, 继续等待页面出现作业入口
                        while time.time() < deadline and "StudentHomeWork" not in (page.url or ""):
                            if not self._open_homework_list(page):
                                page.wait_for_timeout(600)
                            if "StudentHomeWork" in (page.url or ""):
                                break
                page.wait_for_timeout(1200)
                rows = self._read_rows(page)
                result["rows"] = len(rows)
                if not rows:
                    result["status"] = "no_homework"
                    print(f"[{self.display_name}] 该科目没有作业, 窗口保留供核验: {page.url}", flush=True)
                else:
                    chosen = None
                    for row in rows:
                        submitted = bool(row.get("submitted"))
                        expired = bool(row.get("overdue")) and _due_passed(str(row.get("due") or ""))
                        if (not submitted) and (bool(row.get("late_ok")) or not expired):
                            chosen = row
                            break
                    if chosen is None:
                        chosen = rows[0]
                    hid = str(chosen.get("id") or "")
                    clicked = page.evaluate(
                        """(hid) => { const tr = [...document.querySelectorAll('tr[data-hwid]')]
                             .find(t => (t.dataset.hwid || '') === hid);
                             const btn = tr ? tr.querySelector('button[onclick*=Action]') : null;
                             if (!btn) return false; btn.click(); return true; }""",
                        hid,
                    )
                    if clicked:
                        try:
                            page.wait_for_load_state("domcontentloaded", timeout=15_000)
                        except Exception:
                            pass
                        page.wait_for_timeout(2500)
                    result["status"] = "opened"
                    result["task_id"] = hid
                    result["task_title"] = str(chosen.get("title") or "")
                    result["detail_url"] = page.url
                    print(
                        f"[{self.display_name}] 已点开作业: [{hid}] {chosen.get('title')}\n"
                        f"  当前页面: {page.url}\n"
                        f"  请核验作业内容, 完成后关闭浏览器窗口 (或等待超时自动关闭).",
                        flush=True,
                    )
                # 保持窗口打开, 等待用户关闭
                while time.time() < deadline:
                    try:
                        if not browser_ctx.pages:
                            break
                        alive = any(not p.is_closed() for p in browser_ctx.pages)
                        if not alive:
                            break
                    except Exception:
                        break
                    time.sleep(0.5)
                result["status"] = result.get("status", "opened")
                return result
            finally:
                try:
                    browser_ctx.close()
                except Exception:
                    pass
