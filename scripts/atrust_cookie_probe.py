"""测试: 把 aTrust 客户端里的钉钉 cookie 注入浏览器, 看 CAS 钉钉登录能否免扫码回调."""

from __future__ import annotations

import os
import shutil
import sqlite3
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "raw" / "atrust_cookie_probe"
OUT.mkdir(parents=True, exist_ok=True)

SRC = Path(os.environ["APPDATA"]) / "Sangfor" / "aTrust" / "AppCache" / "Cookies"
TMP = OUT / "cookies.sqlite"
shutil.copy2(SRC, TMP)

CHROME_EPOCH_OFFSET = 11644473600
URL = "https://cas.swust.edu.cn/authserver/login?service=https%3A%2F%2Fjwxt.swust.edu.cn%2Fsso%2Fzfiotlogin"


def load_cookies() -> list[dict]:
    con = sqlite3.connect(TMP)
    rows = con.execute(
        "select host_key, name, value, path, expires_utc, is_secure, is_httponly from cookies"
    ).fetchall()
    con.close()

    cookies = []
    for host, name, value, path, exp, secure, httponly in rows:
        if not value:
            continue
        expires = -1
        if exp and exp > 0:
            expires = int(exp / 1_000_000 - CHROME_EPOCH_OFFSET)
        cookies.append(
            {
                "name": name,
                "value": value,
                "domain": host,
                "path": path or "/",
                "expires": expires,
                "secure": bool(secure),
                "httpOnly": bool(httponly),
            }
        )
    return cookies


with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True)
    ctx = browser.new_context(viewport={"width": 1440, "height": 900})
    cookies = load_cookies()
    print("注入 cookie:", [(c["domain"], c["name"]) for c in cookies])
    ctx.add_cookies(cookies)

    page = ctx.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(3000)
    print("落地:", page.url)

    clicked = page.evaluate(
        """
        () => {
          const els = [...document.querySelectorAll('button,a,div,span')].filter(el => {
            const t = (el.innerText || '').trim();
            const r = el.getBoundingClientRect();
            return t === '钉钉登录' && r.width > 0 && r.height > 0;
          });
          if (!els.length) return null;
          els[0].click();
          return els[0].tagName;
        }
        """
    )
    print("点击钉钉登录:", clicked)
    page.wait_for_timeout(8000)

    for p in ctx.pages:
        print("页面:", p.url[:160])
        try:
            print("  文字:", p.inner_text("body")[:300].replace("\n", " | "))
        except Exception:
            pass

    page.screenshot(path=str(OUT / "after_dingtalk.png"))
    print("截图:", OUT / "after_dingtalk.png")
    ctx.close()
    browser.close()
