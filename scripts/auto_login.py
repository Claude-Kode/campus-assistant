"""按平台配置自动填表登录, 并保存会话.

用法:
    uv run python scripts/auto_login.py chaoxing
    uv run python scripts/auto_login.py chaoxing --headed
    uv run python scripts/auto_login.py --list
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
AUTH = ROOT / ".auth"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)

PLATFORMS: dict[str, dict] = {
    "chaoxing": {
        "name": "学习通",
        "url": "https://passport2.chaoxing.com/login?fid=12&refer=http%3A%2F%2Fi.chaoxing.com%2Fbase&space=2",
        "user_sel": "#phone",
        "pass_sel": "#pwd",
        "submit_sel": "#loginBtn",
        "ok_url": "i.chaoxing.com",
        "ok_cookie": "uf",
    },
    "zhihuishu": {
        "name": "智慧树",
        "url": "https://passport.zhihuishu.com/login?service=https%3A%2F%2Fonlineweb.zhihuishu.com%2Fonlinestuh5",
        "user_sel": "input[name='mobile']",
        "pass_sel": "input[type='password']",
        "submit_sel": "button:has-text('登录')",
        "ok_url": "onlineweb.zhihuishu.com",
        "ok_cookie": "CASLOGC",
    },
    "duifene": {
        "name": "对分易",
        "url": "https://www.duifene.com/",
        "user_sel": "#topLogin_tbLoginName",
        "pass_sel": "#topLogin_tbPassword",
        "submit_sel": ".btnlogin",
        "ok_url": "",
        "ok_cookie": "",
        "pre_click": "#ucMenu .login",
        "after_url": "https://www.duifene.com/_UserCenter/PC/CenterStudent.aspx",
    },
}

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))
from campus import credentials

CREDENTIALS: dict[str, tuple[str, str]] = {
    "chaoxing": (credentials.get("chaoxing")["student_id"], credentials.get("chaoxing")["password"]),
    "zhihuishu": (credentials.get("zhihuishu")["student_id"], credentials.get("zhihuishu")["password"]),
    "duifene": (credentials.get("duifene")["phone"], credentials.get("duifene")["password"]),
}


def run(key: str, headed: bool, keep: int, user: str | None, password: str | None) -> int:
    cfg = PLATFORMS[key]
    default_user, default_pass = CREDENTIALS[key]
    user = user or default_user
    password = password or default_pass
    profile = AUTH / key
    profile.mkdir(parents=True, exist_ok=True)

    print(f"[{key}] {cfg['name']}")
    print(f"  入口: {cfg['url']}")
    print(f"  账号: {user}")

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(profile),
            headless=not headed,
            viewport={"width": 1440, "height": 900},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            user_agent=UA,
            args=["--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            page.goto(cfg["url"], wait_until="domcontentloaded", timeout=45_000)
        except PlaywrightError as exc:
            print(f"  导航失败: {exc}")
            ctx.close()
            return 2

        page.wait_for_timeout(2500)

        pre_click = cfg.get("pre_click")
        if pre_click:
            try:
                page.click(pre_click, timeout=8000)
                page.wait_for_timeout(1000)
                print(f"  已点击 {pre_click}")
            except PlaywrightError as exc:
                print(f"  前置点击失败: {str(exc)[:120]}")

        try:
            page.fill(cfg["user_sel"], user, timeout=8000, force=True)
            page.fill(cfg["pass_sel"], password, timeout=8000, force=True)
        except PlaywrightError as exc:
            print(f"  填表失败: {type(exc).__name__}: {str(exc)[:160]}")
            print(f"  当前 URL: {page.url}")
            if headed:
                print("  窗口保留, 请手动登录; 按回车结束")
                input()
            ctx.storage_state(path=str(profile / "state.json"))
            ctx.close()
            return 3

        print("  已填入账号密码, 提交")
        try:
            page.click(cfg["submit_sel"], timeout=8000, force=True)
        except PlaywrightError as exc:
            print(f"  点击失败: {str(exc)[:160]}")

        page.wait_for_timeout(keep * 1000)

        after = cfg.get("after_url")
        if after:
            try:
                page.goto(after, wait_until="domcontentloaded", timeout=30_000)
                page.wait_for_timeout(2500)
            except PlaywrightError as exc:
                print(f"  跳转 {after} 失败: {str(exc)[:120]}")

        final_url = page.url
        cookies = {c["name"] for c in ctx.cookies()}
        printed = page.inner_text("body")[:400].replace("\n", " ") if page.locator("body").count() else ""

        fail_markers = ("密码错误", "账号或密码", "账号不存在", "用户名或密码", "登录失败")
        failed = any(marker in printed for marker in fail_markers)
        still_on_login = "passport2.chaoxing.com" in final_url or "/login" in final_url
        ok_url = cfg["ok_url"] in final_url
        ok_cookie = bool(cfg["ok_cookie"]) and cfg["ok_cookie"] in cookies

        print(f"  最终 URL: {final_url}")
        print(f"  cookie 数: {len(cookies)}  ({', '.join(sorted(cookies)[:8])})")
        if printed:
            print(f"  页面文字: {printed[:200]}")

        if failed:
            print("  >>> 登录失败: 服务端拒绝了这个账号密码")
        elif ok_cookie or (ok_url and not still_on_login):
            print("  >>> 登录成功")
        else:
            print("  >>> 未确认成功, 可能需要验证码或字段不对")

        ctx.storage_state(path=str(profile / "state.json"))
        print(f"  会话已存: {profile / 'state.json'}")

        if headed:
            print("  窗口保留中, 按回车关闭")
            input()

        ctx.close()
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("platform", nargs="?", help="chaoxing / zhihuishu / duifene")
    parser.add_argument("--headed", action="store_true", help="有界面, 方便人工处理验证码")
    parser.add_argument("--keep", type=int, default=6, help="提交后等待秒数")
    parser.add_argument("--user", default=None, help="覆盖默认账号")
    parser.add_argument("--password", default=None, help="覆盖默认密码")
    parser.add_argument("--list", action="store_true")
    args = parser.parse_args()

    if args.list or not args.platform:
        for key, cfg in PLATFORMS.items():
            print(f"{key:12} {cfg['name']:8} {cfg['url']}")
        return 0

    if args.platform not in PLATFORMS:
        print(f"未知平台 {args.platform}, 用 --list 查看")
        return 1
    return run(args.platform, args.headed, args.keep, args.user, args.password)


if __name__ == "__main__":
    raise SystemExit(main())
