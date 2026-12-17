"""摸清实践教学系统的页面结构: 框架、菜单、链接、AJAX 端点.

用法:
    uv run python scripts/sjjx_map.py
"""

from __future__ import annotations

import re
from urllib.parse import urljoin

from campus.adapters.sjjx import session as sj

BASE = "https://sjjx.dean.swust.edu.cn/aexp/"

FRAME_RE = re.compile(r"<(?:iframe|frame)[^>]*\bsrc\s*=\s*[\"']([^\"']+)[\"']", re.I)
HREF_RE = re.compile(r"\bhref\s*=\s*[\"']([^\"']+)[\"']", re.I)
AJAX_RE = re.compile(r"url\s*:\s*[\"']([^\"']+)[\"']", re.I)
TITLE_RE = re.compile(r"<title>(.*?)</title>", re.I | re.S)


def brief(html: str) -> str:
    text = re.sub(r"<script[\s\S]*?</script>", " ", html, flags=re.I)
    text = re.sub(r"<style[\s\S]*?</style>", " ", text, flags=re.I)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def main() -> None:
    client = sj.load_client()
    if client is None:
        print("没有有效会话, 先跑 sjjx_via_cas.py")
        return

    home = client.get(BASE + "stuIndex.jsp")
    html = home.text
    print(f"stuIndex.jsp  {home.status_code}  {len(html)} 字符")
    title = TITLE_RE.search(html)
    print(f"title: {title.group(1).strip() if title else '-'}")

    frames = dict.fromkeys(urljoin(BASE + "stuIndex.jsp", f) for f in FRAME_RE.findall(html))
    ajax = dict.fromkeys(AJAX_RE.findall(html))
    print(f"\n框架 src ({len(frames)}):")
    for f in frames:
        print(f"  {f}")
    print(f"\n首页 AJAX 端点 ({len(ajax)}):")
    for a in ajax:
        print(f"  {urljoin(BASE + 'stuIndex.jsp', a)}")

    for src in frames:
        print(f"\n===== {src} =====")
        try:
            resp = client.get(src)
        except Exception as exc:
            print(f"  失败: {type(exc).__name__}: {exc}")
            continue
        print(f"  HTTP {resp.status_code}  {len(resp.text)} 字符")
        t = TITLE_RE.search(resp.text)
        if t:
            print(f"  title: {t.group(1).strip()}")

        links = []
        for href in HREF_RE.findall(resp.text):
            absolute = urljoin(src, href)
            if absolute.startswith("javascript") or absolute in links:
                continue
            if "sjjx.dean.swust.edu.cn" not in absolute:
                continue
            links.append(absolute)
        print(f"  链接 ({len(links)}):")
        for link in links[:40]:
            print(f"    {link}")

        inner_ajax = dict.fromkeys(urljoin(src, a) for a in AJAX_RE.findall(resp.text))
        if inner_ajax:
            print(f"  AJAX ({len(inner_ajax)}):")
            for a in inner_ajax:
                print(f"    {a}")

        text = brief(resp.text)
        if text:
            print(f"  文本片段: {text[:300]}")


if __name__ == "__main__":
    main()
