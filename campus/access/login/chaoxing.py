"""学习通 (超星) 登录态维护.

手机号 + 密码直接登录, 目前没有滑块. 成功后导出 storage_state,
采集器用这份登录态访问 mooc1-2 的作业列表.
"""

from __future__ import annotations

import time

from playwright.sync_api import sync_playwright

from campus import credentials
from campus import settings
from campus.config import AUTH_DIR, DATA_DIR

LOGIN_URL = settings.url("chaoxing_login")
HOME = settings.url("chaoxing_home")
PROFILE = AUTH_DIR / "chaoxing"
STATE = PROFILE / "state.json"
SHOTS = DATA_DIR / "raw" / "cx_login"

_CREDS = credentials.get("chaoxing")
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
        page.goto(LOGIN_URL, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(3500)

        # 已登录: 登录页会跳走, 或直接没有密码框
        if page.locator("#pwd").count() == 0:
            print("已经是登录状态")
            ctx.storage_state(path=str(STATE))
            ctx.close()
            return True

        page.fill("#phone", PHONE)
        page.fill("#pwd", PASSWORD)
        shot(page, "01_filled")
        page.click("#loginBtn")
        print("已提交登录", flush=True)

        deadline = time.time() + timeout
        ok = False
        while time.time() < deadline:
            page.wait_for_timeout(1500)
            try:
                if page.locator("#pwd").count() == 0:
                    ok = True
                    break
            except Exception:
                pass

        if ok:
            page.wait_for_timeout(2500)
            ctx.storage_state(path=str(STATE))
            print(f"学习通登录成功: {STATE}")
        else:
            shot(page, "02_timeout")
            print("学习通登录失败或超时")
        ctx.close()
        return ok
