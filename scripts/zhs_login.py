"""智慧树登录: 学号登录 -> 选西南科技大学 -> 填账号密码 -> 勾协议 -> 登录.

页面是 Element Plus. 学校下拉必须点 .el-select__wrapper 才能展开,
点里面的文字不会触发.
"""

from __future__ import annotations

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

_PROJECT = Path(__file__).resolve().parent.parent
if str(_PROJECT) not in sys.path:
    sys.path.insert(0, str(_PROJECT))
from campus import credentials, settings
from campus.config import AUTH_DIR, DATA_DIR

ROOT = settings.url("zhihuishu")
PROFILE = AUTH_DIR / "zhihuishu"
SHOTS = DATA_DIR / "raw" / "zhs_login"
SHOTS.mkdir(parents=True, exist_ok=True)

_CREDS = credentials.get("zhihuishu")
STUDENT_ID = _CREDS["student_id"]
PASSWORD = _CREDS["password"]
SCHOOL = str(_CREDS.get("school") or settings.value("zhihuishu", "school") or "")


def shot(page, name: str) -> None:
    try:
        page.screenshot(path=str(SHOTS / f"{name}.png"))
        print("shot", name, flush=True)
    except Exception:
        pass


def main() -> int:
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE), headless=False,
            viewport={"width": 1400, "height": 900}, locale="zh-CN",
            args=["--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            page.goto(ROOT, wait_until="commit", timeout=60_000)
        except Exception as exc:
            print("goto:", type(exc).__name__, flush=True)
        page.wait_for_timeout(8000)
        page.bring_to_front()
        print("URL1:", page.url, flush=True)

        if "passport.zhihuishu.com" not in page.url and page.locator(".el-form-item.school").count() == 0:
            print("已登录, 不用填表", flush=True)
            shot(page, "20_logged_in")
            page.bring_to_front()
            page.wait_for_timeout(900_000)
            ctx.close()
            return 0

        # 学号登录 tab
        try:
            page.get_by_role("tab", name="学号登录").click(timeout=4000)
        except Exception:
            try:
                page.get_by_text("学号登录", exact=True).first.click(timeout=4000)
            except Exception:
                pass
        page.wait_for_timeout(800)

        # 学校下拉
        try:
            page.locator(".el-form-item.school .el-select__wrapper").first.click(timeout=5000)
            page.wait_for_timeout(800)
            inp = page.locator(".el-form-item.school input.el-select__input").first
            inp.fill(SCHOOL)
            page.wait_for_timeout(1500)
            shot(page, "21_school_list")
            page.get_by_role("option", name=SCHOOL, exact=False).first.click(timeout=5000)
            page.wait_for_timeout(800)
        except Exception as exc:
            print("school:", type(exc).__name__, str(exc)[:140], flush=True)
        shot(page, "22_school_done")

        # 账号密码
        try:
            page.get_by_placeholder("请输入您的学号").fill(STUDENT_ID)
            page.get_by_placeholder("请输入密码").fill(PASSWORD)
        except Exception as exc:
            print("fill:", type(exc).__name__, str(exc)[:140], flush=True)

        # 协议: 已勾选就不再点, 避免切换成未勾选
        try:
            box = page.locator("label.privacy-checkbox").first
            if box.count() == 0:
                box = page.locator(".el-checkbox").first
            checked = box.evaluate(
                "el => (el.classList && el.classList.contains('is-checked')) || "
                "!!(el.querySelector('input[type=checkbox]') && el.querySelector('input[type=checkbox]').checked)"
            )
            if not checked:
                box.click(timeout=4000)
                page.wait_for_timeout(400)
            print("agree:", bool(box.evaluate(
                "el => (el.classList && el.classList.contains('is-checked')) || "
                "!!(el.querySelector('input[type=checkbox]') && el.querySelector('input[type=checkbox]').checked)"
            )), flush=True)
        except Exception as exc:
            print("agree:", type(exc).__name__, flush=True)
        page.wait_for_timeout(600)
        shot(page, "23_ready")

        # 登录: 用坐标点, 绕开 Element Plus 的遮挡/动画
        try:
            btn = page.evaluate(
                """() => {
                  const b = [...document.querySelectorAll('button')]
                    .find(e => (e.innerText || '').trim() === '登录');
                  if (!b) return null;
                  const r = b.getBoundingClientRect();
                  return {x: r.x + r.width / 2, y: r.y + r.height / 2, disabled: b.disabled};
                }"""
            )
            print("login_btn:", btn, flush=True)
            if btn:
                page.mouse.click(btn["x"], btn["y"])
        except Exception as exc:
            print("submit:", type(exc).__name__, str(exc)[:120], flush=True)

        page.wait_for_timeout(3000)
        if page.locator(".el-form-item.school").count():
            try:
                page.get_by_placeholder("请输入密码").press("Enter")
            except Exception:
                pass

        for _ in range(14):
            page.wait_for_timeout(1500)
            if "passport.zhihuishu.com" not in page.url:
                break
        page.wait_for_timeout(5000)
        shot(page, "24_after")
        print("URL2:", page.url, flush=True)
        print("TITLE:", page.title(), flush=True)
        try:
            print("BODY:", page.inner_text("body")[:300].replace("\n", " | "), flush=True)
        except Exception:
            pass

        page.bring_to_front()
        page.wait_for_timeout(900_000)
        ctx.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
