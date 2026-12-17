"""U+ 登录 (学号 + 密码, 无验证码).

登录页: http://10.10.15.34/quc/login
成功后会导出 storage_state 到 .auth/uplus/state.json
"""

from __future__ import annotations

import time

from playwright.sync_api import sync_playwright

from campus import credentials
from campus import settings
from campus.config import AUTH_DIR

ENTRY = settings.url("uplus") + "/course/student/group"
PROFILE = AUTH_DIR / "uplus"
STATE = PROFILE / "state.json"

SCHOOL = "西南科技大学"
_CREDS = credentials.get("uplus")
USER = _CREDS["student_id"]
PASSWORD = _CREDS["password"]
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


def login(headed: bool = False, timeout: int = 180) -> bool:
    PROFILE.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE),
            headless=not headed,
            viewport={"width": 1440, "height": 900},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            user_agent=UA,
            args=["--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(ENTRY, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(5000)

        if "/quc/login" not in page.url:
            print("已经是登录状态")
            ctx.storage_state(path=str(STATE))
            ctx.close()
            return True

        # 学校下拉
        try:
            inputs = page.locator("input:visible")
            inputs.nth(0).click(timeout=6000)
            page.wait_for_timeout(400)
            page.keyboard.type(SCHOOL, delay=60)
            page.wait_for_timeout(1500)
            page.evaluate(
                """(school) => {
                  const items = [...document.querySelectorAll(
                    '.el-select-dropdown__item, .el-autocomplete-suggestion li, li'
                  )].filter(el => {
                    const r = el.getBoundingClientRect();
                    const s = getComputedStyle(el);
                    return r.width > 0 && r.height > 0 && s.display !== 'none'
                           && (el.innerText || '').includes(school);
                  });
                  if (items.length) items[0].click();
                }""",
                SCHOOL,
            )
            page.wait_for_timeout(600)
        except Exception:
            pass

        page.fill("input[placeholder*='学号']", USER, timeout=8000)
        page.fill("input[type='password']", PASSWORD, timeout=8000)
        page.click("button:has-text('登录')", timeout=8000)
        print("已提交登录", flush=True)

        deadline = time.time() + timeout
        ok = False
        while time.time() < deadline:
            page.wait_for_timeout(1500)
            if "/quc/login" not in page.url:
                ok = True
                break

        if ok:
            ctx.storage_state(path=str(STATE))
            print(f"U+ 登录成功: {STATE}")
        else:
            print("U+ 登录失败或超时")
        ctx.close()
        return ok
