"""用 CAS 的 TGC 换一张 service ticket, 验证 SSO 会话是否仍然有效.

只发两个请求, 不碰实践教学系统, 不会触发那边的风控.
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

CAS_LOGIN = "https://cas.swust.edu.cn/authserver/login"

SERVICES = [
    "https://sjjx.dean.swust.edu.cn/swust",
    "https://sjjx.dean.swust.edu.cn/aexp/stuIndex.jsp",
]


def main() -> None:
    data = json.loads(STATE.read_text(encoding="utf-8"))
    cas_cookies = [
        c for c in data.get("cookies", []) if "cas.swust.edu.cn" in (c.get("domain") or "")
    ]
    print("CAS cookie:")
    for c in cas_cookies:
        print(f"  {c['name']:10} len={len(c['value']):4} path={c.get('path')}")
    print()

    for service in SERVICES:
        client = httpx.Client(
            follow_redirects=False,
            timeout=25.0,
            headers={"User-Agent": UA},
        )
        for c in cas_cookies:
            client.cookies.set(
                c["name"], c["value"], domain=c["domain"], path=c.get("path") or "/"
            )

        print(f"=== service = {service} ===")
        try:
            resp = client.get(CAS_LOGIN, params={"service": service})
        except Exception as exc:
            print(f"  请求失败: {type(exc).__name__}: {exc}\n")
            continue

        print(f"  状态: {resp.status_code}")
        location = resp.headers.get("location")
        if location:
            print(f"  Location: {location[:220]}")
            if "ticket=ST-" in location:
                print("  >>> 拿到 service ticket, SSO 会话有效 <<<")
        else:
            print(f"  正文 {len(resp.text)} 字符")

        client.close()
        print()


if __name__ == "__main__":
    main()
