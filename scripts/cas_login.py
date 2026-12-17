"""通用 CAS 登录: 给一个 service URL, 签票并兑换, 保存会话.

用法:
    uv run python scripts/cas_login.py https://jwxt.swust.edu.cn/sso/zfiotlogin --key jwxt
    uv run python scripts/cas_login.py https://sjjx.dean.swust.edu.cn/swust/ --key swust-sjjx
"""

from __future__ import annotations

import argparse
import json
import re
from pathlib import Path

import httpx

from campus.adapters.sjjx.cas import UA, mint_ticket

AUTH = Path(__file__).resolve().parent.parent / ".auth"
TITLE_RE = re.compile(r"<title>(.*?)</title>", re.I | re.S)


def save_cookies(client: httpx.Client, key: str) -> Path:
    directory = AUTH / key
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / "session.json"
    jar = [
        {"name": c.name, "value": c.value, "domain": c.domain, "path": c.path}
        for c in client.cookies.jar
        if c.value
    ]
    path.write_text(json.dumps(jar, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("service", help="CAS 保护的 service URL")
    parser.add_argument("--key", required=True, help="保存会话用的短名, 如 jwxt")
    args = parser.parse_args()

    service = args.service
    print(f"service: {service}")

    try:
        ticket = mint_ticket(service)
    except Exception as exc:
        print(f"签票失败: {type(exc).__name__}: {exc}")
        return
    print(f"ticket: {ticket[:36]}...")

    client = httpx.Client(follow_redirects=True, timeout=30.0, headers={"User-Agent": UA})
    try:
        resp = client.get(service, params={"ticket": ticket})
    except Exception as exc:
        print(f"兑换失败: {type(exc).__name__}: {exc}")
        print("检查 aTrust 隧道是否连通")
        return

    print(f"HTTP {resp.status_code}")
    print(f"最终 URL: {resp.url}")
    for hop in resp.history:
        print(f"  {hop.status_code} -> {hop.headers.get('location', '')[:150]}")

    title = TITLE_RE.search(resp.text)
    print(f"title: {title.group(1).strip() if title else '-'}")
    print(f"正文: {len(resp.text)} 字符")

    cookies = [c for c in client.cookies.jar if c.value]
    print(f"cookie ({len(cookies)}):")
    for c in cookies:
        print(f"  {c.domain:26} {c.name:22} len={len(c.value)}")

    if cookies:
        path = save_cookies(client, args.key)
        print(f"已保存: {path}")

    body = resp.text[:500].replace("\n", " ")
    print(f"\n正文前 500: {body}")
    client.close()


if __name__ == "__main__":
    main()
