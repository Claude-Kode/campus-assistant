"""实践教学系统: 实验课表.

首页表格第二张就是已预置的实验项目:

    课程名称 | 项目名称 | 上课时间 | 上课地点 | 指导老师 | 类型 | ...

上课时间格式: "2周星期三9-12节"

隧道断开或会话失效时, 退回最近一次页面快照.
"""

from __future__ import annotations

import html as html_mod
import re
from pathlib import Path

from campus.adapters.sjjx import notices, session
from campus.config import DATA_DIR

SNAPSHOT = DATA_DIR / "raw" / "swust-sjjx" / "live" / "index_action.html"

_TIME = re.compile(r"(\d+)周星期([一二三四五六日天])\s*(\d+)\s*-\s*(\d+)\s*节")
WEEKDAY = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5, "六": 6, "日": 7, "天": 7}


def parse_time(text: str) -> dict | None:
    match = _TIME.search(text or "")
    if not match:
        return None
    week, day, first, last = match.groups()
    return {
        "week": int(week),
        "weekday": WEEKDAY[day],
        "start": int(first),
        "end": int(last),
    }


def _parse_table(html: str) -> list[dict]:
    tables = re.findall(r"<table[^>]*>(.*?)</table>", html, re.S)
    if len(tables) < 2:
        return []
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", tables[1], re.S)
    out: list[dict] = []
    for row in rows:
        cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)
        values = [" ".join(html_mod.unescape(re.sub(r"<[^>]+>", " ", c)).split()) for c in cells]
        if len(values) < 5 or values[0] == "课程名称":
            continue
        timing = parse_time(values[2])
        out.append(
            {
                "course": values[0],
                "project": values[1],
                "time_text": values[2],
                "place": values[3],
                "teacher": values[4],
                "type": values[5] if len(values) > 5 else "",
                **(timing or {}),
            }
        )
    return out


def fetch() -> list[dict]:
    """实时抓; 失败退回快照."""
    try:
        client = notices._client()
        resp = client.get(notices.INDEX)
        if resp.status_code == 200 and session._LOGIN_REDIRECT not in resp.text:
            rows = _parse_table(resp.text)
            if rows:
                return rows
    except Exception:
        pass
    return from_snapshot()


def from_snapshot() -> list[dict]:
    if not SNAPSHOT.exists():
        return []
    return _parse_table(SNAPSHOT.read_text(encoding="utf-8", errors="ignore"))
