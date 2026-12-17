"""学堂在线深层任务适配器 (PlatformTaskAdapter 实现).

流程:
    我的课程 (my-courses/current) -> 点击课程进入学习页 (/learn/space/.../{cid})
    -> 左侧大纲节点 (作业/考试) -> 点击节点进入 exercise/exam 内容页.
"""

from __future__ import annotations

import re
import time
from pathlib import Path
from typing import Any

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

COURSES = settings.url("xuetangx_courses")
LEARN = settings.url("xuetangx_learn")
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


class XuetangxTaskAdapter:
    platform = "xuetangx"
    display_name = "学堂在线"
    data_root = DATA_DIR / "tasks" / "xuetangx"
    runnable_kinds = ("exam", "homework")

    def _state_path(self, ctx: TaskContext) -> Path:
        if ctx.state_file:
            return Path(ctx.state_file)
        if platform_state_path("xuetangx").exists():
            return platform_state_path("xuetangx")
        return AUTH_DIR / "xuetangx" / "state.json"

    def _open_context(self, pw, ctx: TaskContext, headed: bool | None = None):
        state = self._state_path(ctx)
        if not state.exists():
            raise TaskNeedsLogin("没有学堂在线登录态, 先跑 campus xtx login")
        browser = pw.chromium.launch(
            headless=not (ctx.headed if headed is None else headed),
            args=["--force-device-scale-factor=1", "--disable-blink-features=AutomationControlled"],
        )
        context = browser.new_context(
            storage_state=str(state),
            viewport={"width": 1440, "height": 1000},
            locale="zh-CN",
            user_agent=UA,
        )
        return browser, context

    def _check_login(self, page) -> None:
        try:
            if page.locator("span.h_login_login").count() > 0:
                raise TaskNeedsLogin("学堂在线登录态失效, 先跑 campus xtx login")
        except TaskNeedsLogin:
            raise
        except Exception:
            pass

    def _read_courses(self, page) -> list[dict[str, Any]]:
        return page.evaluate(
            """() => { const el = document.querySelector('.singleCourseWrap');
                 if (!el || !el.__vue__) return [];
                 const list = el.__vue__.$props?.listData || el.__vue__.$data?.listData || [];
                 return list.map(c => ({name: c.name, sign: c.course_sign, cid: c.classroom_id, end: c.class_end})); }"""
        )

    def list_courses(self, ctx: TaskContext) -> CourseListResult:
        with sync_playwright() as pw:
            browser, context = self._open_context(pw, ctx)
            try:
                page = context.new_page()
                page.goto(COURSES, wait_until="domcontentloaded", timeout=60_000)
                page.wait_for_timeout(8000)
                self._check_login(page)
                rows = self._read_courses(page)
                courses: list[CourseRef] = []
                for row in rows or []:
                    sign = str(row.get("sign") or "")
                    cid = str(row.get("cid") or "")
                    if not sign or not cid:
                        continue
                    learn_url = LEARN.format(sign=sign, cid=cid)
                    courses.append(
                        CourseRef(
                            platform=self.platform,
                            index=len(courses) + 1,
                            name=str(row.get("name") or ""),
                            course_id=cid,
                            class_id="",
                            entry_url=learn_url,
                            extra={"sign": sign, "classroom_id": cid, "end": row.get("end")},
                        )
                    )
                if not courses:
                    raise TaskError(f"学堂在线未发现课程, 当前 URL={page.url}")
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
                    if course.index == int(token) or course.course_id == token:
                        matches = [course]
                        break
                if not matches:
                    valid = ", ".join(f"{c.index}:{c.name}" for c in courses)
                    raise TaskError(f"课程序号 {token} 不存在, 可选课程: {valid}")
            else:
                low = token.lower()
                for course in courses:
                    sign = str(course.extra.get("sign") or "")
                    if course.course_id == token or sign == token or low in course.name.lower():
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

    def _read_outline(self, page) -> dict[str, Any]:
        body = ""
        try:
            body = page.inner_text("body")
        except Exception:
            pass
        progress = ""
        idx = body.find("学习进度")
        if idx >= 0:
            progress = body[idx:idx + 40].replace("\n", " ").strip()
        locked = "需使用学币兑换" in body or "试学" in body[:400]
        nodes = page.evaluate(
            """() => {
                 const out = [];
                 let chap = '';
                 for (const el of document.querySelectorAll('.menu-title, .menu-content-item[id^=unit-item-]')) {
                   if (el.classList.contains('menu-title')) {
                     chap = (el.innerText||'').trim().replace(/\\s+/g, ' ');
                   } else {
                     out.push({chap,
                               type: (el.querySelector('.item-type')?.innerText||'').trim(),
                               name: (el.querySelector('.item-name')?.innerText||'').trim(),
                               done: !!el.querySelector('.item-status .is-finish'),
                               id: el.id.replace('unit-item-','')});
                   }
                 }
                 return out;
               }"""
        )
        return {"progress": progress, "locked": locked, "nodes": nodes or []}

    def list_tasks(self, ctx: TaskContext, course: CourseRef) -> TaskSnapshot:
        learn_url = course.entry_url or LEARN.format(
            sign=course.extra.get("sign") or course.course_id,
            cid=course.course_id,
        )
        with sync_playwright() as pw:
            browser, context = self._open_context(pw, ctx)
            try:
                page = context.new_page()
                page.goto(learn_url, wait_until="domcontentloaded", timeout=60_000)
                page.wait_for_timeout(8000)
                self._check_login(page)
                outline = self._read_outline(page)
            finally:
                try:
                    browser.close()
                except Exception:
                    pass
        tasks: list[TaskRef] = []
        base = learn_url.rstrip("/")
        for node in outline["nodes"]:
            type_name = str(node.get("type") or "").strip()
            if type_name not in ("作业", "考试"):
                continue
            node_id = str(node.get("id") or "")
            if not node_id:
                continue
            name = str(node.get("name") or "").strip()
            chap = re.sub(r"[\ue000-\uf8ff]", "", str(node.get("chap") or "")).strip()
            title = f"{chap} {name}".strip() if chap else name
            done = bool(node.get("done"))
            locked = bool(outline["locked"])
            kind = "exam" if type_name == "考试" else "homework"
            actionable = (not done) and (not locked)
            if done:
                skip_reason = "已完成"
            elif locked:
                skip_reason = "试学/未解锁"
            else:
                skip_reason = ""
            segment = "exam" if kind == "exam" else "exercise"
            tasks.append(
                TaskRef(
                    platform=self.platform,
                    task_id=node_id,
                    index=len(tasks) + 1,
                    kind=kind,
                    title=title,
                    entry_url=f"{base}/{segment}/{node_id}",
                    actionable=actionable,
                    skip_reason=skip_reason,
                    course_id=course.course_id,
                    class_id="",
                    tab="已完成" if done else "未完成",
                    task_type=type_name,
                    status_text="已完成" if done else ("试学" if locked else "未完成"),
                    extra={
                        "chap": chap,
                        "node_name": name,
                        "node_id": node_id,
                        "done": done,
                        "locked": locked,
                        "progress": outline["progress"],
                        "sign": str(course.extra.get("sign") or ""),
                    },
                )
            )
        return TaskSnapshot(
            platform=self.platform,
            fetched_at=now_iso(),
            course=course,
            tasks=tasks,
            extra={"locked": bool(outline["locked"]), "progress": outline["progress"]},
        )

    def validate_task_scope(self, course: CourseRef, task: TaskRef) -> bool:
        if str(task.course_id) != str(course.course_id):
            return False
        url = str(task.entry_url or "")
        sign = str(course.extra.get("sign") or "")
        if sign and sign not in url:
            return False
        if course.course_id and course.course_id not in url:
            return False
        return True

    def run_dir(self, course: CourseRef) -> Path:
        return self.data_root / str(course.course_id or course.key)

    def build_job(self, ctx: TaskContext, course: CourseRef, task: TaskRef, run_dir: Path) -> JobSpec:
        raise TaskError("学堂在线深层执行尚未接入, 当前支持 courses / tasks / verify")

    # ---------------------------------------------------------------- 交互核验

    def verify_interactive(self, ctx: TaskContext, timeout: float) -> dict[str, Any]:
        deadline = time.time() + max(10.0, float(timeout))
        result: dict[str, Any] = {"platform": self.platform, "status": "timeout"}
        with sync_playwright() as pw:
            browser, context = self._open_context(pw, ctx, headed=True)
            try:
                page = context.new_page()
                page.goto(COURSES, wait_until="domcontentloaded", timeout=60_000)
                page.wait_for_timeout(8000)
                self._check_login(page)
                print(
                    f"[{self.display_name}] 已打开科目选择页: {page.url}\n"
                    f"  请在浏览器窗口里点击一门课程, 脚本会自动打开大纲里的第一个作业/考试内容.",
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
                            if "/learn/" in (p.url or ""):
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
                page.wait_for_timeout(5000)
                print(f"[{self.display_name}] 检测到进入课程学习页: {page.url}, 正在查找作业/考试节点 ...", flush=True)
                candidates = page.evaluate(
                    """() => [...document.querySelectorAll('.menu-content-item[id^=unit-item-]')].map(el => ({
                         id: el.id.replace('unit-item-', ''),
                         type: (el.querySelector('.item-type')?.innerText || '').trim(),
                         name: (el.querySelector('.item-name')?.innerText || '').trim(),
                         done: !!el.querySelector('.item-status .is-finish'),
                         text: (el.innerText || '').trim().replace(/\\s+/g, ' '),
                       })).filter(x => x.type === '作业' || x.type === '考试')"""
                )
                result["rows"] = len(candidates)
                if not candidates:
                    result["status"] = "no_homework"
                    print(f"[{self.display_name}] 该课程没有作业/考试节点, 窗口保留供核验: {page.url}", flush=True)
                else:
                    chosen = next((n for n in candidates if not n.get("done")), candidates[0])
                    node_id = str(chosen.get("id") or "")
                    clicked = page.evaluate(
                        """(id) => { const el = document.getElementById('unit-item-' + id);
                             if (!el) return false; el.scrollIntoView({block: 'center'}); el.click(); return true; }""",
                        node_id,
                    )
                    if clicked:
                        try:
                            page.wait_for_url(re.compile(r"/exercise/|/exam/|/article/"), timeout=15_000)
                        except Exception:
                            page.wait_for_timeout(3000)
                    page.wait_for_timeout(4000)
                    result["status"] = "opened"
                    result["task_id"] = node_id
                    result["task_title"] = f"{chosen.get('type')} {chosen.get('name')}".strip()
                    result["detail_url"] = page.url
                    print(
                        f"[{self.display_name}] 已点开内容: [{chosen.get('type')}] {chosen.get('name')} (node={node_id})\n"
                        f"  当前页面: {page.url}\n"
                        f"  请核验作业/考试内容, 完成后关闭浏览器窗口 (或等待超时自动关闭).",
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
