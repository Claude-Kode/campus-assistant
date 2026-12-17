"""CAS 登录 (手机短信).

流程:
    打开 CAS -> switchTab('1') 切到手机短信 -> 填手机号 -> 点获取动态码
    -> 用户在浏览器里输入短信验证码并点登录 -> 保存 TGC 和 jwxt 会话

不使用钉钉二维码, 避免 iframe 裁切和额外扫码.
"""

from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from campus import settings
from campus.config import AUTH_DIR

SERVICE = settings.url("jwxt_sso")
LOGIN_URL = f"{settings.url('cas')}?service={SERVICE}"

PROFILE = AUTH_DIR / "cas-profile"
CAS_STATE = AUTH_DIR / "swust-atrust" / "state.json"
JWXT_STATE = AUTH_DIR / "jwxt" / "session.json"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


def _merge_cas(cookies: list[dict]) -> None:
    old: dict = {"cookies": [], "origins": []}
    if CAS_STATE.exists():
        try:
            old = json.loads(CAS_STATE.read_text(encoding="utf-8"))
        except Exception:
            pass
    cas_host = settings.host("cas")
    keep = [c for c in old.get("cookies", []) if not (cas_host and cas_host in (c.get("domain") or ""))]
    new = [c for c in cookies if cas_host and cas_host in (c.get("domain") or "")]
    old["cookies"] = keep + new
    old.setdefault("origins", [])
    CAS_STATE.parent.mkdir(parents=True, exist_ok=True)
    CAS_STATE.write_text(json.dumps(old, ensure_ascii=False, indent=2), encoding="utf-8")


def _save_jwxt(cookies: list[dict]) -> int:
    jwxt_host = settings.host("jwxt")
    jar = [
        {
            "name": c["name"],
            "value": c["value"],
            "domain": c.get("domain", ""),
            "path": c.get("path", "/"),
        }
        for c in cookies
        if jwxt_host and jwxt_host in (c.get("domain") or "") and c.get("value")
    ]
    JWXT_STATE.parent.mkdir(parents=True, exist_ok=True)
    JWXT_STATE.write_text(json.dumps(jar, ensure_ascii=False, indent=2), encoding="utf-8")
    return len(jar)


def login_via_sms(phone: str, timeout: int = 300, dry_run: bool = False) -> bool:
    """打开浏览器走短信登录. dry_run=True 时只切到短信页填手机号, 不发验证码."""
    PROFILE.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE),
            headless=False,
            viewport={"width": 1280, "height": 900},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            user_agent=UA,
            args=["--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60_000)
            page.wait_for_timeout(2500)
            page.bring_to_front()

            # CAS 的 switchTab 在部分环境里没有挂到 window 上, 直接切 DOM 更稳
            page.evaluate(
                """
                () => {
                  const pass = document.getElementById('passLogin');
                  const phone = document.getElementById('phoneLogin');
                  if (pass) pass.style.display = 'none';
                  if (phone) {
                    phone.style.display = 'block';
                    phone.classList.remove('tBlank');
                  }
                }
                """
            )
            page.wait_for_timeout(800)
            page.fill("#phone", phone, timeout=8_000)
            page.wait_for_timeout(300)

            if dry_run:
                page.screenshot(path=str(AUTH_DIR / "cas-sms-dryrun.png"))
                print("dry-run: 已切到手机短信登录并填入手机号, 未发送验证码")
                print(f"截图: {AUTH_DIR / 'cas-sms-dryrun.png'}")
                return True

            page.click("#getDynamic", timeout=8_000)
            print("短信已发送. 请在浏览器里输入验证码, 然后点登录 (最多等 5 分钟)")

            ok = False
            for _ in range(max(timeout // 2, 1)):
                page.wait_for_timeout(2_000)
                hosts = [urlparse(p.url).netloc for p in ctx.pages]
                jwxt_host = settings.host("jwxt")
                if any(jwxt_host and h.startswith(jwxt_host) for h in hosts):
                    ok = True
                    break

            cookies = ctx.cookies()
            _merge_cas(cookies)
            print(f"CAS cookie 已保存: {CAS_STATE}")

            if ok:
                count = _save_jwxt(cookies)
                print(f"jwxt cookie {count} 个 -> {JWXT_STATE}")
            else:
                print("未检测到跳转到 jwxt, 登录可能未完成")
                try:
                    page.screenshot(path=str(AUTH_DIR / "cas-sms-timeout.png"))
                except PlaywrightError:
                    pass
            return ok
        finally:
            ctx.close()
