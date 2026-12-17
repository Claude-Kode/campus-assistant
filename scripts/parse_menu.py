"""解析正方的菜单树, 列出所有功能页.

用法:
    uv run python scripts/parse_menu.py
"""

from __future__ import annotations

import json
from pathlib import Path

RAW = Path(__file__).resolve().parent.parent / "data" / "raw" / "swust-jwxt"


def newest() -> Path:
    base = sorted(p for p in RAW.iterdir() if p.is_dir())[-1]
    hits = sorted(base.glob("*cxJsxsMenuList*.json"), key=lambda p: p.stat().st_size)
    return hits[-1]


def walk(node, out: list[dict], depth: int = 0) -> None:
    if isinstance(node, dict):
        if node.get("dyym") or node.get("gnmkmc"):
            out.append(
                {
                    "depth": depth,
                    "name": node.get("mkmc") or node.get("gnmkmc") or "",
                    "func": node.get("gnmkmc") or "",
                    "url": node.get("dyym") or "",
                    "code": node.get("gnmkdm") or "",
                }
            )
        for value in node.values():
            if isinstance(value, (dict, list)):
                walk(value, out, depth + 1)
    elif isinstance(node, list):
        for value in node:
            walk(value, out, depth)


def main() -> None:
    path = newest()
    raw = path.read_text(encoding="utf-8")
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        print("响应不是纯 JSON, 截断显示:")
        print(raw[:600])
        return

    out: list[dict] = []
    walk(data, out)

    print(f"菜单项: {len(out)}\n")
    for item in out:
        if not item["url"]:
            continue
        print(f"{'  ' * min(item['depth'], 3)}{item['name']:14} {item['func']:18} {item['url'][:60]}")


if __name__ == "__main__":
    main()
