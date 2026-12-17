"""用 CAS TGC 静默续期 jwxt 会话.

TGC 还有效时, 不需要短信/二维码, 直接换票登录.
定时任务每次跑一遍, 既刷新 jwxt 会话, 也让 TGC 保持活跃.
"""

from __future__ import annotations

import json
from urllib.parse import urlparse

import httpx

from campus import settings
from campus.adapters.sjjx.cas import UA, mint_ticket
from campus.config import AUTH_DIR

SERVICE = settings.url("jwxt_sso")
JWXT_STATE = AUTH_DIR / "jwxt" / "session.json"


def login_with_tgc() -> bool:
    """用已保存的 TGC 换票并登录 jwxt. TGC 过期返回 False."""
    try:
        ticket = mint_ticket(SERVICE)
    except Exception:
        return False

    try:
        with httpx.Client(follow_redirects=True, timeout=30.0, headers={"User-Agent": UA}) as client:
            resp = client.get(SERVICE, params={"ticket": ticket})
            host = urlparse(str(resp.url)).netloc
            jwxt_host = settings.host("jwxt")
            if not jwxt_host or not host.startswith(jwxt_host):
                return False

            jar = [
                {
                    "name": c.name,
                    "value": c.value,
                    "domain": c.domain,
                    "path": c.path,
                }
                for c in client.cookies.jar
                if c.value and jwxt_host in (c.domain or "")
            ]
            if not jar:
                return False

            JWXT_STATE.parent.mkdir(parents=True, exist_ok=True)
            JWXT_STATE.write_text(json.dumps(jar, ensure_ascii=False, indent=2), encoding="utf-8")
            return True
    except Exception:
        return False
