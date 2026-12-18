"""教务成绩查询.

入口来自菜单快照:
    POST /cjcx/cjcx_cxDgXscj.html?doType=query&gnmkdm=N305005

字段 (正方):
    kcmc 课程 / xf 学分 / cj 成绩 / jd 绩点 / kcxzmc 课程性质
    ksxz 考试性质 / jsxm 教师 / xnmc 学年 / xqmc 学期 / kch 课程号
"""

from __future__ import annotations

import time
from datetime import datetime

from camp import settings
from camp.adapters.jwxt.exams import _client

ENDPOINT = "/cjcx/cjcx_cxDgXscj.html"
PARAMS = {"doType": "query", "gnmkdm": "N305005"}

FIELDS = {
    "course": ("kcmc", "kcmc_mc"),
    "code": ("kch", "kch_id"),
    "credit": ("xf",),
    "score": ("cj", "zcj", "cjck"),
    "gpa": ("jd", "xfjd"),
    "nature": ("kcxzmc", "kclbmc"),
    "exam_type": ("ksxz", "ksxzmc"),
    "teacher": ("jsxm", "xm"),
    "year": ("xnmc",),
    "term": ("xqmc", "xqm"),
}


def _pick(item: dict, names: tuple[str, ...]):
    for name in names:
        value = item.get(name)
        if value not in (None, "", []):
            return value
    return None


def _num(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def fetch_scores(xnm: str | None = None, xqm: str | None = None) -> list[dict]:
    if xnm is None or xqm is None:
        params = settings.jwxt_params()
        xnm = xnm if xnm is not None else str(params.get("xnm") or "")
        xqm = xqm if xqm is not None else str(params.get("xqm") or "")
    payload = {
        "xnm": xnm,
        "xqm": xqm,
        "_search": "false",
        "nd": str(int(datetime.now().timestamp() * 1000)),
        "queryModel.showCount": "100",
        "queryModel.currentPage": "1",
        "queryModel.sortName": "",
        "queryModel.sortOrder": "asc",
    }
    with _client() as client:
        resp = client.post(ENDPOINT, params=PARAMS, data=payload)
        resp.raise_for_status()
        try:
            data = resp.json()
        except Exception as exc:
            raise RuntimeError(f"成绩接口返回的不是 JSON: {resp.status_code}") from exc

    items = data.get("items")
    if items is None:
        code = data.get("code")
        raise RuntimeError(f"成绩接口无 items (code={code}, msg={data.get('message')})")

    rows = []
    for item in items:
        rows.append(
            {
                "course": _pick(item, FIELDS["course"]) or "",
                "code": _pick(item, FIELDS["code"]) or "",
                "credit": _num(_pick(item, FIELDS["credit"])),
                "score": _pick(item, FIELDS["score"]),
                "gpa": _num(_pick(item, FIELDS["gpa"])),
                "nature": _pick(item, FIELDS["nature"]) or "",
                "exam_type": _pick(item, FIELDS["exam_type"]) or "",
                "teacher": _pick(item, FIELDS["teacher"]) or "",
                "year": _pick(item, FIELDS["year"]) or "",
                "term": _pick(item, FIELDS["term"]) or "",
            }
        )
    rows.sort(key=lambda r: (r["year"], r["term"], r["course"]))
    return rows


def fetch_history(years: list[str] | None = None) -> list[dict]:
    """按学年逐个学期查, 合并去重. 用于一次性导出全部成绩."""
    if not years:
        raw = settings.jwxt_params().get("history_years") or []
        years = [str(y) for y in raw]
    seen = set()
    rows: list[dict] = []
    for year in years:
        for term in ("3", "12"):
            try:
                part = fetch_scores(year, term)
            except Exception:
                continue
            for row in part:
                key = (row["course"], row["year"], row["term"], str(row["score"]))
                if key in seen:
                    continue
                seen.add(key)
                rows.append(row)
            # 内网系统限速: 每次请求间隔 1 秒
            time.sleep(1.0)
    rows.sort(key=lambda r: (r["year"], r["term"], r["course"]))
    return rows


def summarize(rows: list[dict]) -> dict:
    total_credit = sum(r["credit"] or 0 for r in rows)
    weighted = 0.0
    credit_sum = 0.0
    gpa_sum = 0.0
    gpa_credit = 0.0
    for row in rows:
        score = _num(row["score"])
        credit = row["credit"] or 0
        if score is not None and credit:
            weighted += score * credit
            credit_sum += credit
        if row["gpa"] is not None and credit:
            gpa_sum += row["gpa"] * credit
            gpa_credit += credit
    return {
        "count": len(rows),
        "total_credit": round(total_credit, 2),
        "weighted_score": round(weighted / credit_sum, 2) if credit_sum else None,
        "weighted_gpa": round(gpa_sum / gpa_credit, 3) if gpa_credit else None,
    }


def _score_text(row: dict) -> str:
    value = row["score"]
    return "" if value is None else str(value)


def render_markdown(rows: list[dict], meta: dict | None = None) -> str:
    stats = summarize(rows)
    meta = meta or {}
    subtitle = f"共 {stats['count']} 门 · {stats['total_credit']} 学分"
    if stats["weighted_score"] is not None:
        subtitle += f" · 加权平均 {stats['weighted_score']}"
    if stats["weighted_gpa"] is not None:
        subtitle += f" · 加权绩点 {stats['weighted_gpa']}"

    lines = ["# 成绩单", "", f"> {subtitle}", "", "| 学期 | 课程 | 学分 | 成绩 | 绩点 | 性质 | 教师 |", "|---|---|---|---|---|---|---|"]
    for row in rows:
        term = f"{row['year']} {row['term']}".strip()
        credit = "" if row["credit"] is None else f"{row['credit']:g}"
        gpa = "" if row["gpa"] is None else f"{row['gpa']:g}"
        lines.append(
            f"| {term} | {row['course']} | {credit} | {_score_text(row)} | "
            f"{gpa} | {row['nature']} | {row['teacher']} |"
        )
    return "\n".join(lines) + "\n"


def format_compact(rows: list[dict]) -> str:
    stats = summarize(rows)
    head = f"成绩 {stats['count']} 门 | {stats['total_credit']} 学分"
    if stats["weighted_score"] is not None:
        head += f" | 加权平均 {stats['weighted_score']}"
    if stats["weighted_gpa"] is not None:
        head += f" | 加权绩点 {stats['weighted_gpa']}"
    lines = [head]
    for row in rows:
        credit = "" if row["credit"] is None else f"{row['credit']:g}"
        lines.append(
            f"{row['course'][:18]:<20}{_score_text(row):>5}  {credit:>4}  {row['nature']}"
        )
    return "\n".join(lines)
