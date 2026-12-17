"""dump 某个页面的链接与交互元素, 并落盘 HTML 供离线查看.

用法:
    uv run python scripts/sjjx_detail.py
    uv run python scripts/sjjx_detail.py teachn/teachnAction/index.action
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from campus.adapters.sjjx import session as sj

BASE = "https://sjjx.dean.swust.edu.cn"
OUT = Path(__file__).resolve().parent.parent / "data" / "raw" / "swust-sjjx" / "live"

A_RE = re.compile(
    r"<a\b([^>]*)>([\s\S]*?)</a>", re.I
)
HREF_RE = re.compile(r"\bhref\s*=\s*[\"']([^\"']+)[\"']", re.I)
ONCLICK_RE = re.compile(r"\bonclick\s*=\s*[\"']([^\"']+)[\"']", re.I)
JS_FN_RE = re.compile(r"function\s+(\w+)\s*\(([^)]*)\)")


def strip_tags(html: str) -> str:
    text = re.sub(r"<[^>]+>", " ", html)
    return re.sub(r"\s+", " ", text).strip()


def main() -> None:
    rel = sys.argv[1] if len(sys.argv) > 1 else "teachn/teachnAction/index.action"
    url = rel if rel.startswith("http") else f"{BASE}/{rel.lstrip('/')}"

    client = sj.load_client()
    if client is None:
        print("没有有效会话")
        return

    resp = client.get(url)
    html = resp.text
    OUT.mkdir(parents=True, exist_ok=True)
    name = rel.rsplit("/", 1)[-1].replace(".", "_")
    path = OUT / f"{name}.html"
    path.write_text(html, encoding="utf-8")

    print(f"HTTP {resp.status_code}  {len(html)} 字符")
    print(f"已保存: {path}\n")

    print("----- 链接 -----")
    seen: dict[str, str] = {}
    for attrs, label in A_RE.findall(html):
        href_match = HREF_RE.search(attrs)
        href = href_match.group(1) if href_match else "(no href)"
        text = strip_tags(label)
        if not text and not href:
            continue
        seen.setdefault(f"{href}", text)
        print(f"  [{text[:34]:34}] -> {href}")

    print("\n----- onclick -----")
    for handler in dict.fromkeys(ONCLICK_RE.findall(html)):
        print(f"  {handler[:160]}")

    print("\n----- 页面内 JS 函数 -----")
    for fn, args in JS_FN_RE.findall(html):
        if fn.lower().startswith(("adjust", "window", "$")):
            continue
        print(f"  {fn}({args})")

    print("\n----- form -----")
    for action, method in re.findall(
        r"<form\b[^>]*\baction\s*=\s*[\"']([^\"']*)[\"'][^>]*", html, re.I
    ):
        print(f"  {action}")
    for method_attr in re.findall(r"<form\b([^>]*)>", html, re.I):
        if "post" in method_attr.lower():
            print(f"  (POST 表单) {method_attr[:120]}")


if __name__ == "__main__":
    main()
