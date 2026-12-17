"""检查 getXskbByParam 响应结构, 找出课表条目在哪一层.

用法:
    uv run python scripts/inspect_kb.py [文件名]
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

RAW = Path(__file__).resolve().parent.parent / "data" / "raw" / "swust-jwxt"


def newest(*patterns: str) -> Path:
    base = sorted(p for p in RAW.iterdir() if p.is_dir())[-1]
    for pattern in patterns:
        hits = sorted(base.glob(pattern), key=lambda p: p.stat().st_size)
        if hits:
            return hits[-1]
    raise SystemExit(f"{base} 下没有匹配 {patterns} 的文件")


def shape(value, depth: int = 0) -> str:
    if isinstance(value, dict):
        return f"dict({len(value)})"
    if isinstance(value, list):
        return f"list({len(value)})"
    return type(value).__name__


def main() -> None:
    name = sys.argv[1] if len(sys.argv) > 1 else "*getXskbByParam*.json"
    path = newest(name)
    data = json.loads(path.read_text(encoding="utf-8"))
    print(f"文件: {path.name}  {path.stat().st_size} bytes")

    body = data.get("data", data)
    print(f"\n顶层 code={data.get('code')!r}  message={data.get('message')!r}")
    print("\ndata 的键:")
    for key, value in body.items():
        print(f"  {key:24} {shape(value)}")

    print("\n找最长的列表:")
    candidates = []
    for key, value in body.items():
        if isinstance(value, list):
            candidates.append((len(value), key, value))
    candidates.sort(reverse=True)

    for length, key, value in candidates[:3]:
        print(f"\n===== {key}  ({length} 条) =====")
        for item in value[:2]:
            if isinstance(item, dict):
                print("  字段:", list(item.keys()))
                print("  内容:", json.dumps(item, ensure_ascii=False)[:600])
            else:
                print("  ", item)


if __name__ == "__main__":
    main()
