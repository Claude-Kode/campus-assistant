"""从 getXskbByParam 响应里抽出干净课表.

用法:
    uv run python scripts/parse_kb.py
"""

from __future__ import annotations

import json
from pathlib import Path

RAW = Path(__file__).resolve().parent.parent / "data" / "raw" / "swust-jwxt"

WANT = [
    ("kcmc", "课程"),
    ("xqjmc", "星期"),
    ("jcs", "节次"),
    ("cdmc", "地点"),
    ("xm", "教师"),
    ("zcd", "周次"),
    ("xf", "学分"),
    ("kch", "课程号"),
]


def newest() -> Path:
    base = sorted(p for p in RAW.iterdir() if p.is_dir())[-1]
    hits = sorted(base.glob("*getXskbByParam*.json"), key=lambda p: p.stat().st_size)
    return hits[-1]


def pick(item: dict, key: str):
    value = item.get(key)
    if value in (None, "", []):
        return ""
    return value


def main() -> None:
    path = newest()
    data = json.loads(path.read_text(encoding="utf-8"))
    body = data.get("data", {})
    lessons = body.get("kbList") or []

    print(f"文件: {path.name}   条目: {len(lessons)}\n")

    rows = []
    for lesson in lessons:
        row = {label: pick(lesson, key) for key, label in WANT}
        rows.append(row)

    keys = [label for _, label in WANT if any(r[label] for r in rows)]
    print("  ".join(f"{k:<10}" for k in keys))
    print("-" * 100)
    for row in rows:
        print("  ".join(f"{str(row[k])[:10]:<10}" for k in keys))

    print()
    courses = sorted({row["课程"] for row in rows if row["课程"]})
    print(f"共 {len(courses)} 门课:")
    for name in courses:
        print(f"  - {name}")


if __name__ == "__main__":
    main()
