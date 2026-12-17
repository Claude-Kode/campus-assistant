"""探测评教页面结构: 课程列表 / 表单控件 / 提交接口.

只读, 不提交任何评价.
用法:
    uv run python scripts/probe_eval.py
"""

from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

from campus.config import AUTH_DIR, DATA_DIR

STATE = AUTH_DIR / "jwxt" / "session.json"
OUT = DATA_DIR / "raw" / "eval"
OUT.mkdir(parents=True, exist_ok=True)

BASE = "https://jwxt.swust.edu.cn"
URL = f"{BASE}/xspjgl/xspj_cxXspjIndex.html?doType=details&gnmkdm=N401605"


def main() -> None:
    cookies = json.loads(STATE.read_text(encoding="utf-8"))
    captured = []

    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        ctx = browser.new_context(locale="zh-CN", viewport={"width": 1400, "height": 1000})
        ctx.add_cookies(
            [
                {
                    "name": c["name"],
                    "value": c["value"],
                    "domain": c["domain"],
                    "path": c["path"],
                }
                for c in cookies
                if c.get("value") and c.get("domain")
            ]
        )
        page = ctx.new_page()

        def on_response(resp) -> None:
            url = resp.url
            if any(x in url.lower() for x in (".js", ".css", ".png", ".jpg", ".svg", ".woff")):
                return
            try:
                body = resp.text()
            except Exception:
                return
            if len(body) < 80:
                return
            captured.append(
                {
                    "url": resp.url,
                    "method": resp.request.method,
                    "status": resp.status,
                    "post": resp.request.post_data,
                    "body": body[:4000],
                }
            )

        page.on("response", on_response)
        page.goto(URL, wait_until="domcontentloaded", timeout=90_000)
        page.wait_for_timeout(8000)

        print("URL:", page.url)
        print("TITLE:", page.title())
        page.screenshot(path=str(OUT / "list.png"), full_page=True)
        (OUT / "list.html").write_text(page.content(), encoding="utf-8")

        text = page.inner_text("body")
        (OUT / "list.txt").write_text(text, encoding="utf-8")
        print("TEXT:", text[:600].replace("\n", " | "))

        info = page.evaluate(
            """() => {
              const vis = el => {
                const r = el.getBoundingClientRect();
                return r.width > 0 && r.height > 0;
              };
              const links = [...document.querySelectorAll('a,button,[role=button]')]
                .filter(vis)
                .map(el => ({tag: el.tagName, text: (el.innerText || '').trim().slice(0, 40),
                             href: el.getAttribute('href') || '',
                             onclick: (el.getAttribute('onclick') || '').slice(0, 80)}))
                .filter(x => x.text);
              const inputs = [...document.querySelectorAll('input,select,textarea')]
                .filter(vis)
                .map(el => ({tag: el.tagName, type: el.type, name: el.name, id: el.id,
                             cls: (el.className || '').toString().slice(0, 40)}));
              return {links, inputs};
            }"""
        )
        print("LINKS:", json.dumps(info["links"][:20], ensure_ascii=False))
        print("INPUTS:", json.dumps(info["inputs"][:20], ensure_ascii=False))

        (OUT / "captured.json").write_text(
            json.dumps(captured, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        print(f"captured {len(captured)} responses -> {OUT}")

        browser.close()


if __name__ == "__main__":
    main()
