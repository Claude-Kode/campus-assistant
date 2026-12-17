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

from campus import settings
from campus.adapters.jwxt.exams import _client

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


def _is_fail(row: dict) -> bool:
    score = _num(row["score"])
    return score is not None and score < 60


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


def render_html(rows: list[dict], fetched_at: str) -> str:
    stats = summarize(rows)
    sub = f"{stats['count']} 门 · {stats['total_credit']} 学分"
    if stats["weighted_score"] is not None:
        sub += f" · 加权平均 {stats['weighted_score']}"
    if stats["weighted_gpa"] is not None:
        sub += f" · 加权绩点 {stats['weighted_gpa']}"

    body = []
    for row in rows:
        term = f"{row['year']} {row['term']}".strip()
        credit = "" if row["credit"] is None else f"{row['credit']:g}"
        gpa = "" if row["gpa"] is None else f"{row['gpa']:g}"
        cls = "fail" if _is_fail(row) else ""
        body.append(
            f'<tr class="{cls}">'
            f'<td class="term">{term}</td>'
            f'<td class="course">{row["course"]}</td>'
            f'<td class="credit">{credit}</td>'
            f'<td class="score">{_score_text(row)}</td>'
            f'<td class="gpa">{gpa}</td>'
            f'<td class="nature">{row["nature"]}</td>'
            f'<td class="teacher">{row["teacher"]}</td>'
            "</tr>"
        )

    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<style>
  * {{ box-sizing: border-box; }}
  body {{ margin: 0; padding: 36px; background: #f2f3f5;
         font-family: "Microsoft YaHei", "Segoe UI", system-ui; color: #1f2329; }}
  .card {{ width: 1080px; margin: 0 auto; background: #fff; border-radius: 18px;
           padding: 32px 36px 26px; box-shadow: 0 10px 30px rgba(0,0,0,.06); }}
  header {{ display: flex; align-items: baseline; gap: 14px; padding-bottom: 16px;
            border-bottom: 1px solid #eceef1; }}
  h1 {{ margin: 0; font-size: 26px; letter-spacing: .5px; }}
  .sub {{ color: #8a8f99; font-size: 13px; }}
  .stamp {{ margin-left: auto; color: #b6bbc2; font-size: 12px; }}
  table {{ width: 100%; border-collapse: collapse; margin-top: 4px; }}
  th {{ text-align: left; font-size: 12px; color: #9aa0a8; font-weight: 600;
        padding: 14px 8px 8px; border-bottom: 1px solid #eceef1; }}
  td {{ padding: 11px 8px; font-size: 13.5px; border-bottom: 1px dashed #eff1f4; }}
  tr:last-child td {{ border-bottom: 0; }}
  .term {{ width: 132px; color: #8a8f99; font-size: 12px; }}
  .course {{ font-weight: 600; font-size: 14px; }}
  .credit {{ width: 56px; color: #6b7280; }}
  .score {{ width: 64px; font-weight: 700; color: #604FFD; font-variant-numeric: tabular-nums; }}
  .gpa {{ width: 64px; color: #6b7280; font-variant-numeric: tabular-nums; }}
  .nature {{ width: 84px; color: #9aa0a8; font-size: 12px; }}
  .teacher {{ width: 90px; color: #9aa0a8; font-size: 12px; }}
  tr.fail .score {{ color: #e5484d; }}
</style></head><body>
<div class="card">
  <header><h1>成绩单</h1><span class="sub">{sub}</span>
    <span class="stamp">数据时间 {fetched_at}</span></header>
  <table>
    <thead><tr><th>学期</th><th>课程</th><th>学分</th><th>成绩</th>
      <th>绩点</th><th>性质</th><th>教师</th></tr></thead>
    <tbody>{''.join(body)}</tbody>
  </table>
</div>
</body></html>"""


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
