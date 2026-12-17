"""对分易登录态维护.

网页端用手机号 + 密码登录, 目前没有验证码. 成功后导出 storage_state.
登录入口在首页右下角 "登录", 点开后才出现表单.
"""

from __future__ import annotations

import time

from playwright.sync_api import sync_playwright

from campus import credentials
from campus import settings
from campus.config import AUTH_DIR, DATA_DIR

HOME = settings.url("duifene")
CENTER = settings.url("duifene_center")
PROFILE = AUTH_DIR / "duifene"
STATE = PROFILE / "state.json"
SHOTS = DATA_DIR / "raw" / "dfn_login"

_CREDS = credentials.get("duifene")
PHONE = _CREDS["phone"]
PASSWORD = _CREDS["password"]
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


def shot(page, name: str) -> None:
    try:
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SHOTS / f"{name}.png"))
    except Exception:
        pass


def login(headed: bool = False, timeout: int = 180) -> bool:
    PROFILE.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE),
            headless=not headed,
            viewport={"width": 1400, "height": 900},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            user_agent=UA,
            args=["--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(HOME, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(3500)

        # 已登录: 直接进中心页
        page.goto(CENTER, wait_until="domcontentloaded", timeout=45_000)
        page.wait_for_timeout(2500)
        body = ""
        try:
            body = page.inner_text("body")
        except Exception:
            pass
        if "CenterStudent" in page.url and "登录超时" not in body and "同学" in body[:400]:
            print("已经是登录状态")
            ctx.storage_state(path=str(STATE))
            ctx.close()
            return True

        page.goto(HOME, wait_until="domcontentloaded", timeout=45_000)
        page.wait_for_timeout(3000)
        page.click("#btnLogin")
        page.wait_for_timeout(1200)

        page.fill("#topLogin_tbLoginName", PHONE)
        page.fill("#topLogin_tbPassword", PASSWORD)
        shot(page, "01_filled")
        page.click(".btnlogin")
        print("已提交登录", flush=True)

        deadline = time.time() + timeout
        ok = False
        while time.time() < deadline:
            page.wait_for_timeout(1500)
            if "CenterStudent" in page.url:
                ok = True
                break

        if ok:
            page.wait_for_timeout(2000)
            ctx.storage_state(path=str(STATE))
            print(f"对分易登录成功: {STATE}")
        else:
            shot(page, "02_timeout")
            print("对分易登录失败或超时")
        ctx.close()
        return ok
