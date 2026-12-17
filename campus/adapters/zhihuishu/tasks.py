"""智慧树作业清单采集.

为什么不用接口:
    taskList 要求前端生成的 secretStr 签名, 而且**只返回未完成**的 39 条,
    已完成的任务根本不在这份响应里. 所以直接解析页面 DOM.

页面结构:
    .homework-test-content-item   一张任务卡
      .title-text                 作业名
      .info                       开始时间 / 截止时间 / 成绩
      .status-actions             去完成 / 去补交 / 已完成

页面顶部还会写 "共 49 个任务 / 待完成 39 个", 用它做完整性校验.
"""

from __future__ import annotations

import json
import re
import time
from datetime import date, datetime
from pathlib import Path

from playwright.sync_api import sync_playwright

from campus import settings
from campus.config import AUTH_DIR, DATA_DIR

_CFG = settings.zhihuishu()
COURSE_NAME = str(_CFG.get("course_name") or "")
COURSE_ID = str(_CFG.get("course_id") or "")
CLASS_ID = str(_CFG.get("class_id") or "")
MAP_UID = str(_CFG.get("map_uid") or "")

STATE = AUTH_DIR / "zhihuishu" / "state.json"
OUT = DATA_DIR / "out" / str(_CFG.get("out_dir") or "zhihuishu")


def task_url() -> str:
    """当前智慧树课程的任务页地址, 来自 config/app.json 的 zhihuishu 配置."""
    base = settings.url("zhihuishu").rstrip("/")
    return f"{base}/singleCourse/taskAndExam/{COURSE_ID}/{CLASS_ID}?mapUid={MAP_UID}"


TASK_URL = task_url()

LOGIN_FORM = ".el-form-item.school"
CARD = ".homework-test-content-item"

DATE_RE = re.compile(r"(\d{1,2})月(\d{1,2})日\s*(\d{1,2}:\d{2})")
TOTAL_RE = re.compile(r"共\s*(\d+)\s*个任务")
TODO_RE = re.compile(r"待完成\s*(\d+)\s*个")

PARSE_CARDS = """() => {
  return [...document.querySelectorAll('.homework-test-content-item')].map(c => ({
    name: (c.querySelector('.title-text')?.innerText || '').trim(),
    info: (c.querySelector('.info')?.innerText || '').replace(/\\n/g, ' | '),
    status: (c.querySelector('.status-actions')?.innerText || '').replace(/\\n/g, ' ').trim(),
    right: (c.querySelector('.test-right')?.innerText || '').replace(/\\n/g, ' | '),
  }));
}"""


class NeedsLogin(RuntimeError):
    """登录态失效, 需要重新登录."""


def _guess_date(month: int, day: int, hhmm: str) -> str | None:
    today = date.today()
    year = today.year
    if month < today.month - 6:
        year += 1
    elif month > today.month + 6:
        year -= 1
    try:
        return datetime.strptime(f"{year}-{month:02d}-{day:02d} {hhmm}", "%Y-%m-%d %H:%M").strftime(
            "%Y-%m-%d %H:%M:%S"
        )
    except ValueError:
        return None


def _parse_info(info: str) -> dict:
    out = {"start": None, "end": None, "score": None}
    for label, key in (("开始时间", "start"), ("截止时间", "end")):
        idx = info.find(label)
        if idx == -1:
            continue
        match = DATE_RE.search(info[idx:])
        if match:
            out[key] = _guess_date(int(match.group(1)), int(match.group(2)), match.group(3))
    idx = info.find("成绩")
    if idx != -1:
        match = re.search(r"成绩\s*\|\s*(-?\d+(?:\.\d+)?)", info[idx:])
        if match:
            out["score"] = float(match.group(1))
    return out


def _parse_cards(raw: list[dict], tab: str) -> list[dict]:
    tasks = []
    for item in raw:
        name = item.get("name") or ""
        if not name:
            continue
        meta = _parse_info(item.get("info") or "")
        status = item.get("status") or ""
        score = meta["score"]
        if score is None:
            match = re.search(r"成绩\s*(-?\d+(?:\.\d+)?)", status)
            if match:
                score = float(match.group(1))
        tasks.append(
            {
                "name": name,
                "status": status,
                # 已完成 tab 里的就是已完成, 状态文案可能是 "已完成" 也可能是 "成绩 30 分"
                "done": tab == "已完成" or "已完成" in status,
                "start": meta["start"],
                "end": meta["end"],
                "score": score,
                "tab": tab,
            }
        )
    return tasks


def fetch(timeout: float = 90.0, retries: int = 2) -> dict:
    """抓完整作业清单 (未完成 + 已完成)."""
    if not STATE.exists():
        raise NeedsLogin(f"没有登录态: {STATE}")

    last: Exception | None = None
    for attempt in range(retries + 1):
        try:
            return _fetch_once(timeout)
        except NeedsLogin:
            raise
        except Exception as exc:
            last = exc
            time.sleep(2 + attempt * 3)

    raise RuntimeError(f"采集失败: {type(last).__name__}: {last}") from last


def _fetch_once(timeout: float) -> dict:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        ctx = browser.new_context(
            storage_state=str(STATE), locale="zh-CN", viewport={"width": 1400, "height": 1000}
        )
        page = ctx.new_page()
        try:
            page.goto(TASK_URL, wait_until="domcontentloaded", timeout=90_000)
            if settings.host("zhihuishu_login") in page.url or page.locator(LOGIN_FORM).count():
                raise NeedsLogin("页面跳到了登录页")

            deadline = time.time() + timeout
            while time.time() < deadline and not page.locator(CARD).count():
                page.wait_for_timeout(1000)
            if not page.locator(CARD).count():
                raise NeedsLogin("作业列表没渲染出来, 可能登录态过期")

            header = page.inner_text("body")[:400]
            total_match = TOTAL_RE.search(header)
            todo_match = TODO_RE.search(header)
            expected_total = int(total_match.group(1)) if total_match else None
            expected_todo = int(todo_match.group(1)) if todo_match else None

            undone = _parse_cards(page.evaluate(PARSE_CARDS), "未完成")

            clicked = page.evaluate(
                """() => {
                  const tabs = [...document.querySelectorAll('*')].filter(el => {
                    const t = (el.innerText || '').trim();
                    return t === '已完成' && el.children.length <= 2;
                  });
                  if (!tabs.length) return false;
                  tabs[tabs.length - 1].click();
                  return true;
                }"""
            )
            done: list[dict] = []
            if clicked:
                page.wait_for_timeout(5000)
                done = _parse_cards(page.evaluate(PARSE_CARDS), "已完成")

            return {
                "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
                "course_id": COURSE_ID,
                "class_id": CLASS_ID,
                "expected_total": expected_total,
                "expected_undone": expected_todo,
                "tasks": undone + done,
                "undone_count": len(undone),
                "done_count": len(done),
            }
        finally:
            browser.close()


def write(data: dict) -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "tasks.json"
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")

    now = datetime.now()
    undone = [t for t in data["tasks"] if not t["done"]]
    done = [t for t in data["tasks"] if t["done"]]
    upcoming = [
        t for t in undone
        if t["end"] and datetime.strptime(t["end"], "%Y-%m-%d %H:%M:%S") >= now
    ]

    def fmt(value: str | None) -> str:
        return value[:16] if value else "-"

    lines = [
        f"# {COURSE_NAME or '智慧树'} - 作业清单",
        "",
        f"> 抓取时间 {data['fetched_at']} · 共 {len(data['tasks'])} 个任务 · "
        f"未完成 {len(undone)} · 已完成 {len(done)}",
        "",
        "## 接下来到期",
        "",
        "| 截止时间 | 作业 | 状态 |",
        "|---|---|---|",
    ]
    for task in sorted(upcoming, key=lambda x: x["end"]):
        lines.append(f"| {fmt(task['end'])} | {task['name']} | {task['status']} |")

    lines += ["", "## 未完成 (含已过期)", "", "| 截止时间 | 作业 | 状态 |", "|---|---|---|"]
    for task in sorted(undone, key=lambda x: x["end"] or "9999"):
        lines.append(f"| {fmt(task['end'])} | {task['name']} | {task['status']} |")

    lines += ["", "## 已完成", "", "| 截止时间 | 作业 | 得分 |", "|---|---|---|"]
    for task in sorted(done, key=lambda x: x["end"] or ""):
        score = "-" if task["score"] is None else task["score"]
        lines.append(f"| {fmt(task['end'])} | {task['name']} | {score} |")

    md = OUT / "tasks.md"
    md.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return md


def format_compact(data: dict) -> str:
    now = datetime.now()
    undone = [t for t in data["tasks"] if not t["done"]]
    upcoming = [
        t for t in undone
        if t["end"] and datetime.strptime(t["end"], "%Y-%m-%d %H:%M:%S") >= now
    ]
    submittable = [
        t for t in undone
        if "补交" in (t.get("status") or "") or (t.get("end") and datetime.strptime(t["end"], "%Y-%m-%d %H:%M:%S") >= now)
    ]
    expected = data.get("expected_total")
    head = (
        f"作业 {len(data['tasks'])} 个 | 可提交 {len(submittable)} | 未完成 {len(undone)} | "
        f"已完成 {data.get('done_count', 0)} | 未到期 {len(upcoming)}"
    )
    if expected is not None and expected != len(data["tasks"]):
        head += f" | 警告: 页面总计 {expected}, 实际抓到 {len(data['tasks'])}"
    rows = [head]
    for task in sorted(upcoming, key=lambda x: x["end"]):
        rows.append(f"{task['end'][5:16]}  {task['name']}  ({task['status']})")
    if not upcoming:
        rows.append("没有未到期的作业")
    return "\n".join(rows)
