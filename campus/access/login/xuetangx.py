"""学堂在线登录态维护.

入口: 官网顶部 "登录" 弹窗 (span.h_login_login), 不是 /login 路由.
登录方式: 手机号 + 密码, 提交后弹腾讯滑块 (tcaptcha).
滑块属于人机校验, 脚本不代拖, 只负责把表单填好并等你拖完.
"""

from __future__ import annotations

import time

from playwright.sync_api import sync_playwright

from campus import credentials
from campus import settings
from campus.config import AUTH_DIR, DATA_DIR

HOME = settings.url("xuetangx")
COURSES = settings.url("xuetangx_courses")
PROFILE = AUTH_DIR / "xuetangx"
STATE = PROFILE / "state.json"
SHOTS = DATA_DIR / "raw" / "xtx_login"

_CREDS = credentials.get("xuetangx")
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


def logged_in(page) -> bool:
    try:
        return page.locator("span.h_login_login").count() == 0
    except Exception:
        return False


def login(headed: bool = True, timeout: int = 600) -> bool:
    PROFILE.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE),
            headless=not headed,
            viewport={"width": 1440, "height": 1000},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            user_agent=UA,
            args=[
                "--disable-blink-features=AutomationControlled",
                # 系统 DPI 150%, 不强制 100% 时验证码 iframe 的点击坐标会偏
                "--force-device-scale-factor=1",
                "--high-dpi-support=1",
            ],
            ignore_default_args=["--enable-automation"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(HOME, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(5000)
        page.bring_to_front()

        if logged_in(page):
            print("已经是登录状态")
            ctx.storage_state(path=str(STATE))
            ctx.close()
            return True

        page.locator("span.h_login_login").first.click(timeout=8000)
        page.wait_for_timeout(2000)
        page.get_by_text("手机登录", exact=True).first.click(timeout=6000)
        page.wait_for_timeout(1500)

        page.fill("input[name=phone]", PHONE)
        page.fill(".el-dialog input[type=password]", PASSWORD)
        page.wait_for_timeout(400)
        shot(page, "01_filled")
        page.locator(".el-dialog button.submit-btn").first.click(timeout=6000)
        print("已提交登录: 如果弹滑块, 请在窗口里拖一下", flush=True)

        deadline = time.time() + timeout
        ok = False
        while time.time() < deadline:
            page.wait_for_timeout(2000)
            try:
                if logged_in(page):
                    ok = True
                    break
            except Exception:
                pass

        if ok:
            page.wait_for_timeout(2500)
            ctx.storage_state(path=str(STATE))
            print(f"学堂在线登录成功: {STATE}")
        else:
            shot(page, "02_timeout")
            caption = ""
            try:
                caption = page.inner_text(".el-dialog")[:120]
            except Exception:
                pass
            print(f"等待超时, 登录未完成. 弹窗内容: {caption}")
        ctx.close()
        return ok
