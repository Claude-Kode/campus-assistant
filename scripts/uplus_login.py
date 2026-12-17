"""U+ (EduPlus) 自动登录: 选学校 -> 学号 -> 密码.

登录页 http://10.10.15.34/quc/login, 无验证码.
"""

from __future__ import annotations

import sys
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / ".auth" / "uplus"
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from campus import credentials

ENTRY = "http://10.10.15.34/course/student/group"
SCHOOL = "西南科技大学"
_CREDS = credentials.get("uplus")
USER = _CREDS["student_id"]
PASSWORD = _CREDS["password"]

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


def main() -> int:
    headed = "--headed" in sys.argv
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
        page.goto(ENTRY, wait_until="domcontentloaded", timeout=45_000)
        page.wait_for_timeout(5000)
        print(f"落地: {page.url}")

        inputs = page.locator("input:visible")
        count = inputs.count()
        print(f"可见输入框: {count}")
        for i in range(count):
            el = inputs.nth(i)
            print(f"  [{i}] type={el.get_attribute('type')} ph={el.get_attribute('placeholder')} cls={el.get_attribute('class')}")

        # 1) 学校下拉
        try:
            inputs.nth(0).click(timeout=6000)
            page.wait_for_timeout(500)
            page.keyboard.type(SCHOOL, delay=80)
            page.wait_for_timeout(2000)
            picked = page.evaluate(
                """
                (school) => {
                  const items = [...document.querySelectorAll(
                    '.el-select-dropdown__item, .el-autocomplete-suggestion li, li'
                  )].filter(el => {
                    const r = el.getBoundingClientRect();
                    const s = getComputedStyle(el);
                    return r.width > 0 && r.height > 0 && s.display !== 'none'
                           && (el.innerText || '').includes(school);
                  });
                  if (!items.length) return null;
                  items[0].click();
                  return items[0].innerText.trim().slice(0, 40);
                }
                """,
                SCHOOL,
            )
            print(f"学校: {picked or '未选中'}")
            page.wait_for_timeout(800)
        except PlaywrightError as exc:
            print(f"选学校失败: {str(exc)[:140]}")

        # 2) 学号 + 密码
        try:
            page.fill("input[placeholder*='学号']", USER, timeout=8000)
            page.fill("input[type='password']", PASSWORD, timeout=8000)
            print("已填入学号和密码")
        except PlaywrightError as exc:
            print(f"填表失败: {str(exc)[:140]}")

        # 3) 登录
        try:
            page.click("button:has-text('登录')", timeout=8000)
            print("已点击登录")
        except PlaywrightError as exc:
            print(f"点击登录失败: {str(exc)[:140]}")

        page.wait_for_timeout(8000)
        print(f"最终 URL: {page.url}")

        host = urlparse(page.url).netloc
        on_login = "/quc/login" in page.url
        print("登录结果:", "失败(仍在登录页)" if on_login else "离开登录页")
        if not on_login:
            body = page.inner_text("body")[:400].replace("\n", " ") if page.locator("body").count() else ""
            print(f"页面文字: {body}")
        else:
            body = page.inner_text("body")[:300].replace("\n", " ") if page.locator("body").count() else ""
            print(f"页面文字: {body}")
            shots = ROOT / "data" / "raw" / "uplus"
            shots.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(shots / "login_failed.png"))
            print(f"已截图: {shots / 'login_failed.png'}")

        ctx.storage_state(path=str(PROFILE / "state.json"))
        print(f"会话已存: {PROFILE / 'state.json'}")
        ctx.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
