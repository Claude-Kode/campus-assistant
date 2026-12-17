"""摸正方教务系统的接口结构: 菜单、课表、考试.

用法:
    uv run python scripts/jwxt_map.py
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import httpx

AUTH = Path(__file__).resolve().parent.parent / ".auth" / "jwxt" / "session.json"
BASE = "https://jwxt.swust.edu.cn"
OUT = Path(__file__).resolve().parent.parent / "data" / "raw" / "swust-jwxt"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)

TITLE_RE = re.compile(r"<title>(.*?)</title>", re.I | re.S)


def build_client() -> httpx.Client:
    client = httpx.Client(
        base_url=BASE,
        follow_redirects=True,
        timeout=30.0,
        headers={"User-Agent": UA, "Accept-Language": "zh-CN,zh;q=0.9"},
    )
    data = json.loads(AUTH.read_text(encoding="utf-8"))
    for item in data:
        if not item.get("value"):
            continue
        client.cookies.set(
            item["name"],
            item["value"],
            domain=item.get("domain") or "",
            path=item.get("path") or "/",
        )
    return client


def probe(client: httpx.Client, url: str, *, label: str = "", method: str = "GET", data=None) -> None:
    try:
        resp = client.request(method, url, data=data)
    except Exception as exc:
        print(f"  {label or url}: {type(exc).__name__}: {exc}")
        return
    ctype = (resp.headers.get("content-type") or "").split(";")[0]
    title = TITLE_RE.search(resp.text[:4000])
    print(
        f"  {label or url}\n"
        f"    {resp.status_code}  {ctype}  {len(resp.content)}B  -> {resp.url}"
    )
    if title:
        print(f"    title: {title.group(1).strip()}")
    low = resp.text.lower()
    if "login_slogin" in str(resp.url):
        print("    >>> 被踢回登录页, 会话失效")


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    client = build_client()

    print("===== 首页 =====")
    probe(client, "/xtgl/index_initMenu.html?jsdm=xs", label="index_initMenu")

    home = client.get("/xtgl/index_initMenu.html?jsdm=xs")
    html = home.text
    (OUT / "index_initMenu.html").write_text(html, encoding="utf-8")

    links = sorted(set(re.findall(r"[\"'](/[a-zA-Z0-9_/]+\.html[^\"']*)[\"']", html)))
    print(f"\n首页里出现的 .html 路径 ({len(links)}):")
    for link in links[:30]:
        print(f"  {link}")

    menu_codes = sorted(set(re.findall(r"gnmkdm=([A-Za-z0-9]+)", html)))
    print(f"\ngnmkdm 菜单码: {menu_codes[:20]}")

    print("\n===== 常见业务端点探测 =====")
    probes = [
        ("课表(学生)", "POST", "/jwglxt/kbcx/xskbcx_cxXsKb.html?gnmkdm=N2151",
         {"xnm": "2026", "xqm": "3", "kzlx": "ck"}),
        ("考试信息", "POST", "/jwglxt/kwgl/kscx_cxXsksxxIndex.html?doType=query&gnmkdm=N358105",
         {"xnm": "2026", "xqm": "3", "_search": "false", "nd": "1", "queryModel.showCount": "100",
          "queryModel.currentPage": "1", "queryModel.sortName": "", "queryModel.sortOrder": "asc"}),
        ("成绩", "POST", "/jwglxt/cjcx/cjcx_cxDgXscj.html?doType=query&gnmkdm=N305005",
         {"xnm": "2026", "xqm": "3", "_search": "false", "nd": "1", "queryModel.showCount": "100",
          "queryModel.currentPage": "1", "queryModel.sortName": "", "queryModel.sortOrder": "asc"}),
        ("菜单接口", "POST", "/xtgl/index_cxMenuByUsergroup.html?gnmkdm=index", {}),
    ]
    for label, method, url, data in probes:
        probe(client, url, label=label, method=method, data=data)

    print("\n===== 菜单 HTML 抓取 (若存在) =====")
    for url in ("/xtgl/index_cxMenu.html?gnmkdm=index", "/xtgl/index_cxMenu.html"):
        probe(client, url, label="菜单")

    client.close()


if __name__ == "__main__":
    main()
