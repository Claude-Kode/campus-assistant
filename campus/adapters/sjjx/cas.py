"""用 CAS 的 TGC 换 service ticket, 免密登进实践教学系统.

链路:

    GET https://cas.swust.edu.cn/authserver/login?service=<app>
        (带 TGC cookie)
      -> 302 https://sjjx.dean.swust.edu.cn/swust?ticket=ST-xxxx
      -> 实践教学系统校验 ticket, 种下自己的会话 cookie

关键点:
  * TGC 存在 .auth/swust-atrust/state.json, 来自一次 aTrust 门户扫码登录.
  * ticket 是一次性的, 而且有有效期, 必须现签现用.
  * 前提是 aTrust 隧道连着 - 校方大概率只对内网源 IP 放行, 隧道断了就是连不上.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import httpx

from campus import settings
from campus.config import AUTH_DIR

CAS_STATE = AUTH_DIR / "swust-atrust" / "state.json"
CAS_LOGIN = settings.url("cas")

APP_URL = settings.url("sjjx_app")
APP_HOME = settings.url("sjjx_home")

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)

_TICKET = re.compile(r"ticket=(ST-[^&]+)")


class CasError(RuntimeError):
    pass


def cas_cookies() -> list[dict]:
    if not CAS_STATE.exists():
        raise CasError(f"没有 CAS 会话文件: {CAS_STATE}")
    data = json.loads(CAS_STATE.read_text(encoding="utf-8"))
    cas_host = settings.host("cas")
    cookies = [
        c
        for c in data.get("cookies", [])
        if cas_host and cas_host in (c.get("domain") or "") and c.get("name") and c.get("value")
    ]
    if not any(c["name"] == "TGC" for c in cookies):
        raise CasError("CAS 会话里没有 TGC, 需要重新扫码登录一次 aTrust")
    return cookies


def _apply(client: httpx.Client, cookies: list[dict]) -> None:
    for c in cookies:
        client.cookies.set(
            c["name"], c["value"], domain=c["domain"], path=c.get("path") or "/"
        )


def mint_ticket(service: str = APP_URL) -> str:
    """用 TGC 换一张针对 service 的 ticket."""
    with httpx.Client(
        follow_redirects=False, timeout=25.0, headers={"User-Agent": UA}
    ) as client:
        _apply(client, cas_cookies())
        resp = client.get(CAS_LOGIN, params={"service": service})

    location = resp.headers.get("location", "")
    match = _TICKET.search(location)
    if resp.status_code != 302 or not match:
        raise CasError(
            f"CAS 没有签发 ticket (HTTP {resp.status_code}), TGC 可能已过期"
        )
    return match.group(1)


def login_via_cas(service: str = APP_URL) -> tuple[httpx.Client, str]:
    """签票并兑换, 返回已带会话的客户端和落地 URL."""
    ticket = mint_ticket(service)

    client = httpx.Client(
        follow_redirects=True, timeout=30.0, headers={"User-Agent": UA}
    )
    resp = client.get(service, params={"ticket": ticket})
    return client, str(resp.url)
