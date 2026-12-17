"""解析 aTrust 的 clientResource 响应, 列出学校所有已发布的应用.

用法:
    uv run python scripts/list_atrust_apps.py
"""

from __future__ import annotations

import json
from pathlib import Path

RAW = Path(__file__).resolve().parent.parent / "data" / "raw" / "swust-atrust"


def newest_resource() -> Path:
    base = sorted(p for p in RAW.iterdir() if p.is_dir())[-1]
    hits = sorted(base.glob("*clientResource*.json"), key=lambda p: p.stat().st_size)
    if not hits:
        raise SystemExit(f"{base} 下没有 clientResource 响应")
    return hits[-1]


def walk(node, out: list[dict]) -> None:
    if isinstance(node, dict):
        if node.get("accessAddress") and node.get("name"):
            out.append(node)
        else:
            for value in node.values():
                walk(value, out)
    elif isinstance(node, list):
        for value in node:
            walk(value, out)


def main() -> None:
    path = newest_resource()
    data = json.loads(path.read_text(encoding="utf-8"))
    apps: list[dict] = []
    walk(data, apps)

    print(f"来源: {path.name}   应用数: {len(apps)}\n")
    print(f"{'模式':8} {'名称':28} {'地址'}")
    print("-" * 110)
    for app in sorted(apps, key=lambda a: a.get("name", "")):
        name = app.get("name", "")[:26]
        model = app.get("accessModel", "")
        addr = app.get("accessAddress", "")
        print(f"{model:8} {name:28} {addr[:70]}")

    interesting = ("教务", "jw", "课表", "成绩", "选课", "考试", "学工", "图书馆", "一卡通")
    print("\n----- 可能是教务系统的候选 -----")
    for app in apps:
        blob = f"{app.get('name','')} {app.get('accessAddress','')}".lower()
        if any(k in blob for k in interesting):
            print(f"  {app.get('name')}  [{app.get('accessModel')}]")
            print(f"    {app.get('accessAddress')}")


if __name__ == "__main__":
    main()
