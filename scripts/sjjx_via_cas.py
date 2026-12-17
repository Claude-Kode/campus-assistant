"""走 CAS 换票登入实践教学, 并抓一次首页.

前置条件: aTrust 隧道必须连着.

用法:
    uv run python scripts/sjjx_via_cas.py
"""

from __future__ import annotations

from campus.adapters.sjjx import session as sj
from campus.adapters.sjjx.cas import APP_HOME, CasError, login_via_cas


def main() -> int:
    try:
        client, landing = login_via_cas()
    except CasError as exc:
        print(f"CAS 失败: {exc}")
        return 2
    except Exception as exc:
        print(f"网络失败: {type(exc).__name__}: {exc}")
        print("大概率是 aTrust 隧道没连, 先连上再跑")
        return 3

    print(f"落地 URL: {landing}")
    print("会话 cookie:")
    for cookie in client.cookies.jar:
        if cookie.value:
            print(f"  {cookie.domain:28} {cookie.name:20} len={len(cookie.value)}")

    resp = client.get(APP_HOME)
    print()
    print(f"首页: HTTP {resp.status_code}  {resp.url}  {len(resp.text)} 字符")
    if "window.location=\"login.jsp\"" in resp.text:
        print(">>> 仍然是未登录状态, ticket 兑换没成功")
        return 4

    print(">>> 已登录")
    path = sj.save_cookies(client)
    print(f"会话已保存: {path}")

    print()
    print("正文前 1200 字符:")
    print(resp.text[:1200])
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
