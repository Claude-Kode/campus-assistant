"""探查实践教学系统的 CAS 兑换端点.

对每个候选 service 现签一张票, 观察:
  - 重定向链
  - 是否种下会话 cookie
  - 落地页内容
"""

from __future__ import annotations

import httpx

from campus.adapters.sjjx.cas import UA, mint_ticket

BASE = "https://sjjx.dean.swust.edu.cn"

CANDIDATES = [
    f"{BASE}/swust/",
    f"{BASE}/swust",
    f"{BASE}/aexp/stuIndex.jsp",
    f"{BASE}/",
    f"{BASE}/aexp/",
]

PROBE_AFTER = f"{BASE}/aexp/stuIndex.jsp"


def describe(resp: httpx.Response) -> None:
    print(f"  状态: {resp.status_code}")
    print(f"  最终: {resp.url}")
    for hop in resp.history:
        loc = hop.headers.get("location", "")
        print(f"     {hop.status_code} -> {loc[:180]}")
    setc = resp.headers.get_list("set-cookie") if hasattr(resp.headers, "get_list") else []
    if setc:
        print(f"  Set-Cookie: {len(setc)} 条")
        for s in setc:
            print(f"     {s[:100]}")
    body = resp.text
    print(f"  正文 {len(body)} 字符")
    snippet = body[:260].replace("\n", " ").strip()
    print(f"  {snippet}")


def main() -> None:
    for service in CANDIDATES:
        print(f"=== service = {service} ===")
        try:
            ticket = mint_ticket(service)
        except Exception as exc:
            print(f"  签票失败: {type(exc).__name__}: {exc}\n")
            continue
        print(f"  ticket: {ticket[:32]}...")

        client = httpx.Client(follow_redirects=True, timeout=30.0, headers={"User-Agent": UA})
        try:
            resp = client.get(service, params={"ticket": ticket})
        except Exception as exc:
            print(f"  请求失败: {type(exc).__name__}: {exc}\n")
            client.close()
            continue
        describe(resp)

        cookie_count = sum(1 for c in client.cookies.jar if c.value)
        print(f"  客户端 cookie 数: {cookie_count}")

        if cookie_count:
            after = client.get(PROBE_AFTER)
            logged = 'window.location="login.jsp"' not in after.text
            print(f"  复查 {PROBE_AFTER} -> {after.status_code}, 登录状态: {logged}")

        client.close()
        print()


if __name__ == "__main__":
    main()
