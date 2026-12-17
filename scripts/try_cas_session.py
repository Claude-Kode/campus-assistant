"""带着 aTrust/CAS 的 cookie 去访问实践教学的入口, 看能不能直接进去.

不改任何状态, 只发 GET, 打印重定向链和最终落地页.
"""

from __future__ import annotations

import json
from pathlib import Path

import httpx

STATE = Path(__file__).resolve().parent.parent / ".auth" / "swust-atrust" / "state.json"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)

TARGETS = [
    "https://sjjx.dean.swust.edu.cn/swust",
    "https://sjjx.dean.swust.edu.cn/aexp/stuIndex.jsp",
]


def load_cookies() -> list[dict]:
    data = json.loads(STATE.read_text(encoding="utf-8"))
    return data.get("cookies", [])


def main() -> None:
    cookies = load_cookies()
    print(f"state.json 里 {len(cookies)} 个 cookie:")
    for c in cookies:
        exp = c.get("expires")
        alive = "session" if not exp or exp < 0 else "persist"
        print(f"  {c['domain']:28} {c['name']:24} {alive}")
    print()

    for target in TARGETS:
        client = httpx.Client(follow_redirects=True, timeout=25.0, headers={"User-Agent": UA})
        applied = 0
        for c in cookies:
            domain = c.get("domain") or ""
            name = c.get("name") or ""
            value = c.get("value") or ""
            if not name or not value:
                continue
            try:
                client.cookies.set(name, value, domain=domain, path=c.get("path") or "/")
                applied += 1
            except Exception:
                pass

        print(f"=== {target}  (注入 {applied} 个 cookie) ===")
        try:
            resp = client.get(target)
        except Exception as exc:
            print(f"  请求失败: {type(exc).__name__}: {exc}\n")
            continue

        print(f"  最终状态: {resp.status_code}")
        print(f"  最终 URL: {resp.url}")
        if resp.history:
            print("  重定向链:")
            for hop in resp.history:
                print(f"    {hop.status_code} -> {hop.headers.get('location', '')[:160]}")
        body = resp.text
        print(f"  正文 {len(body)} 字符")
        lowered = body.lower()
        for marker in ("login.jsp", "authserver", "window.location", "cas"):
            if marker in lowered:
                print(f"  命中关键字: {marker}")
        print("  正文前 300 字符:")
        print("  " + body[:300].replace("\n", " "))
        print()


if __name__ == "__main__":
    main()
