"""在原始录制里按关键词定位.

用法:
    uv run python scripts/find_in_raw.py swust-atrust sjjx
    uv run python scripts/find_in_raw.py swust-atrust 实践 --context 300
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

RAW = Path(__file__).resolve().parent.parent / "data" / "raw"


def latest_dir(platform: str) -> Path:
    base = RAW / platform
    if not base.is_dir():
        raise SystemExit(f"没有 {platform} 的录制: {base}")
    dirs = sorted(p for p in base.iterdir() if p.is_dir())
    if not dirs:
        raise SystemExit(f"{base} 下没有录制目录")
    return dirs[-1]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("platform")
    parser.add_argument("keyword")
    parser.add_argument("--context", type=int, default=200)
    parser.add_argument("--max-hits", type=int, default=20)
    parser.add_argument("--dir", default=None)
    args = parser.parse_args()

    directory = RAW / args.platform / args.dir if args.dir else latest_dir(args.platform)
    print(f"目录: {directory}\n")

    hits = 0
    for file in sorted(directory.iterdir()):
        if not file.is_file() or file.suffix in {".jsonl", ".log"}:
            continue
        try:
            text = file.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if args.keyword not in text:
            continue
        for match in re.finditer(re.escape(args.keyword), text):
            start = max(0, match.start() - args.context)
            end = min(len(text), match.end() + args.context)
            snippet = text[start:end].replace("\n", " ")
            print(f"--- {file.name} @ {match.start()} ---")
            print(snippet)
            print()
            hits += 1
            if hits >= args.max_hits:
                print(f"... 已达上限 {args.max_hits} 条")
                return 0
    if not hits:
        print(f"没找到 {args.keyword!r}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
