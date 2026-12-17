"""教务课表 -> 日程表.

接口: POST /jw/controller/common/sykbsj/getXskbByParam
字段: kcmc 课程 / xqjmc 星期 / jcs 节次 / cdmc 地点 / xm 教师 / zcd 周次

节次对应的作息时间来自 data/semester.json 的 periods, 不再硬编码.
"""

from __future__ import annotations

import json
import re

from campus.data import agenda
from campus.data import semester
from campus import settings
from campus.adapters.jwxt.exams import _client
from campus.config import DATA_DIR

ENDPOINT = "/jw/controller/common/sykbsj/getXskbByParam"
PAYLOAD = {"jsdm": "xs", **settings.jwxt_params()}
RAW = DATA_DIR / "raw" / "swust-jwxt"

PERIODS = semester.periods()

WEEKDAYS = {
    "星期一": 1, "星期二": 2, "星期三": 3, "星期四": 4,
    "星期五": 5, "星期六": 6, "星期日": 7, "星期天": 7,
}

CLEAN = re.compile(r"[（(].*?[)）]")

# 用户明确不再上的课, 导入和渲染时都跳过; 名单在 config/app.json 的 exclude_courses
EXCLUDED = tuple(settings.excluded_courses())


def fetch_kb() -> list[dict]:
    """拉整学期课表. 需要 aTrust 隧道 + jwxt 会话."""
    with _client() as client:
        resp = client.post(ENDPOINT, data=PAYLOAD)
        resp.raise_for_status()
        payload = resp.json()
        if payload.get("code") not in (0, 200):
            raise RuntimeError(f"课表接口返回 {payload.get('code')}: {payload.get('message')}")
        return (payload.get("data") or {}).get("kbList") or []


def fetch_from_snapshot() -> list[dict] | None:
    """隧道断开时的兜底: 用最近一次抓包里非空的课表."""
    if not RAW.exists():
        return None
    files = sorted(
        RAW.glob("*/*getXskbByParam*.json"),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for path in files:
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            kb = (payload.get("data") or {}).get("kbList") or []
        except Exception:
            continue
        if kb:
            return kb
    return None


def _span(jcs: str) -> tuple[str, str] | None:
    nums = [int(x) for x in re.findall(r"\d+", jcs or "")]
    if not nums:
        return None
    first, last = min(nums), max(nums)
    start = PERIODS.get(first)
    end = PERIODS.get(last)
    if not start or not end:
        return None
    return start[0], end[1]


def to_events(items: list[dict]) -> list[dict]:
    events = []
    for item in items:
        weekday = WEEKDAYS.get((item.get("xqjmc") or "").strip())
        span = _span(item.get("jcs") or "")
        weeks = agenda.parse_weeks(item.get("zcd") or "")
        if not weekday or not span or not weeks:
            continue
        title = CLEAN.sub("", item.get("kcmc") or "").strip()
        if any(key in title for key in EXCLUDED):
            continue
        events.append(
            {
                "title": title,
                "kind": "class",
                "weekday": weekday,
                "weeks": weeks,
                "start": span[0],
                "end": span[1],
                "place": CLEAN.sub("", item.get("cdmc") or "").strip(),
                "teacher": item.get("xm") or "",
                "source": "jwxt",
            }
        )
    return events


def import_into_calendar(use_live: bool = True) -> tuple[int, int, str]:
    """把课表写进日程表, 覆盖上一次导入的课程.

    use_live=True 时优先实时拉取, 失败退回最近一次抓包快照.
    返回 (新增, 移除, 数据来源).
    """
    source = "live"
    items: list[dict] | None = None
    if use_live:
        try:
            items = fetch_kb()
        except Exception:
            items = None
    if not items:
        items = fetch_from_snapshot()
        source = "snapshot"
        if not items:
            raise RuntimeError("实时拉取失败, 也没有可用的课表快照")

    data = agenda.load()
    old = [e for e in data["events"] if e.get("source") == "jwxt"]
    before = len(old)
    # 重新导入会重建 jwxt 事件, 先把用户加的跳过/暂停标记按 key 记下来
    overrides: dict[tuple, dict] = {}
    for e in old:
        marks = {k: e[k] for k in ("skip_weeks", "skip_dates", "paused") if k in e}
        if marks:
            overrides[(e.get("title"), e.get("weekday"), e.get("start"))] = marks
    data["events"] = [e for e in data["events"] if e.get("source") != "jwxt"]

    events = to_events(items)
    seen = set()
    added = 0
    for event in events:
        key = (event["title"], event["weekday"], event["start"], tuple(event["weeks"]))
        if key in seen:
            continue
        seen.add(key)
        marks = overrides.get((event["title"], event.get("weekday"), event.get("start")))
        if marks:
            event.update(marks)
        agenda.add_event(data, **event)
        added += 1

    agenda.save(data)
    return added, before, source
