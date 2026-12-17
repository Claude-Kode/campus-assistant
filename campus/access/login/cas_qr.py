"""CAS 微信扫码登录.

统一认证页默认就是微信登录 tab, 二维码 278x240 正常显示, 不需要覆盖层.
扫完后浏览器会跳到 jwxt, 此时保存 CAS cookie (TGC) 和 jwxt 会话.

扫一次码拿到 TGC 之后, jwxt 会话由 TGC 静默续期. 注意 TGC 是绝对 24 小时,
不会因为换票而延长, 过期后需要重新扫码.
"""

from __future__ import annotations

import json
import time

from playwright.sync_api import sync_playwright

from campus import settings
from campus.config import AUTH_DIR

PROFILE = AUTH_DIR / "cas-profile"
CAS_STATE = AUTH_DIR / "swust-atrust" / "state.json"
JWXT_STATE = AUTH_DIR / "jwxt" / "session.json"

SERVICE = settings.url("jwxt_sso")
LOGIN_URL = f"{settings.url('cas')}?service={SERVICE}"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


def save_cookies(cookies: list[dict]) -> bool:
    cas_host = settings.host("cas")
    jwxt_host = settings.host("jwxt")
    cas = [c for c in cookies if cas_host and cas_host in (c.get("domain") or "")]
    if not any(c["name"] == "TGC" for c in cas):
        print("没有 TGC, 登录未完成, 不覆盖旧会话")
        return False

    old: dict = {}
    if CAS_STATE.exists():
        try:
            old = json.loads(CAS_STATE.read_text(encoding="utf-8"))
        except Exception:
            old = {}
    keep = [c for c in old.get("cookies", []) if not (cas_host and cas_host in (c.get("domain") or ""))]
    old["cookies"] = keep + cas
    old.setdefault("origins", [])
    CAS_STATE.parent.mkdir(parents=True, exist_ok=True)
    CAS_STATE.write_text(json.dumps(old, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"CAS cookie 已保存: {CAS_STATE}")

    jwxt = [c for c in cookies
            if jwxt_host and jwxt_host in (c.get("domain") or "") and c.get("value")]
    if jwxt:
        jar = [{"name": c["name"], "value": c["value"],
                "domain": c.get("domain", ""), "path": c.get("path", "/")} for c in jwxt]
        JWXT_STATE.parent.mkdir(parents=True, exist_ok=True)
        JWXT_STATE.write_text(json.dumps(jar, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"jwxt cookie {len(jar)} 个 -> {JWXT_STATE}")
    else:
        print("WARN 有 TGC 但没有 jwxt cookie")

    for cookie in cas:
        if cookie["name"] == "TGC" and (cookie.get("expires") or 0) > 0:
            print("TGC 有效期至: " + time.strftime("%m-%d %H:%M", time.localtime(cookie["expires"])))
            break
    return True


def login_via_qr(timeout: int = 900) -> bool:
    """打开 CAS 登录页 (默认微信扫码), 等跳转到 jwxt 后保存 cookie."""
    PROFILE.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE),
            headless=False,
            viewport={"width": 1100, "height": 800},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            user_agent=UA,
            args=["--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(3000)
        page.bring_to_front()
        print("请用微信扫码登录", flush=True)

        deadline = time.time() + timeout
        last_note = 0.0
        while time.time() < deadline:
            page.wait_for_timeout(1000)
            for candidate in list(ctx.pages):
                if candidate.url.startswith(settings.url("jwxt")):
                    print("已跳转 jwxt", flush=True)
                    page = candidate
                    deadline = 0
                    break
            if deadline == 0:
                break
            now = time.time()
            if now - last_note > 120:
                last_note = now
                print(f"等待扫码, 还剩 {int(deadline - now)}s", flush=True)

        cookies = ctx.cookies()
        ok = save_cookies(cookies)
        page.wait_for_timeout(1500)
        ctx.close()

    return ok
