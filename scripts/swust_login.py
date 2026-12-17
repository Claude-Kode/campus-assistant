"""西南科技大学实践教学系统 - 两阶段登录 (不依赖浏览器, 不依赖 OCR).

阶段 1: 取验证码
    uv run python scripts/swust_login.py captcha

阶段 2: 提交
    uv run python scripts/swust_login.py submit --user <学号> --captcha ab3d

密码从 --password 或环境变量 SWUST_PASSWORD 读, 都没有就交互输入.
密码永远不落盘.
"""

from __future__ import annotations

import argparse
import getpass
import os


def main() -> int:
    parser = argparse.ArgumentParser(description="实践教学系统两阶段登录")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("captcha", help="取一张验证码, 并存下会话 cookie")

    submit = sub.add_parser("submit", help="带着验证码提交登录")
    submit.add_argument("--user", required=True, help="学号")
    submit.add_argument("--captcha", required=True, help="验证码图片里的 4 个字符")
    submit.add_argument("--password", default=None, help="密码, 不给则交互输入")

    args = parser.parse_args()

    from campus.adapters import sjjx as sj

    if args.cmd == "captcha":
        client = sj.new_client()
        resp = client.get("/aexp/login.jsp")
        print(f"login.jsp  {resp.status_code}  {len(resp.content)}B")
        path = sj.fetch_captcha(client)
        sj.save_cookies(client)
        print(f"验证码: {path}")
        return 0

    password = args.password or os.environ.get("SWUST_PASSWORD")
    if not password:
        password = getpass.getpass("密码: ")

    client = sj.new_client()
    if not sj.restore_cookies(client):
        print("没有会话 cookie, 请先跑 captcha 阶段")
        return 2

    ok, message = sj.login(
        client, user=args.user, password=password, captcha=args.captcha
    )
    print(f"{'OK' if ok else 'FAIL'}  {message}")
    if ok:
        sj.save_cookies(client)
        print(f"cookie 已保存: {sj.COOKIE_FILE}")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
