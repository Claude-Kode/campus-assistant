"""用站点自己的 md5.js 校验我们的 hashlib 结果是否一致.

零风险: 只加载登录页并执行它自带的 hex_md5, 不提交任何凭据.
"""

from __future__ import annotations

import hashlib

from playwright.sync_api import sync_playwright

LOGIN_URL = "https://sjjx.dean.swust.edu.cn/aexp/login.jsp"

CASES = ["student-id-placeholder", "password-placeholder", "abc", "", "  123  "]


def main() -> None:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(headless=True)
        page = browser.new_page()
        page.goto(LOGIN_URL, wait_until="load", timeout=30_000)
        has_fn = page.evaluate("typeof hex_md5 === 'function'")
        print(f"hex_md5 可用: {has_fn}")
        if not has_fn:
            print("页面上没有 hex_md5, 检查 md5.js 是否加载")
            browser.close()
            return

        for text in CASES:
            js = page.evaluate("(s) => hex_md5(s)", text)
            py = hashlib.md5(text.encode("utf-8")).hexdigest()
            flag = "OK" if js == py else "MISMATCH"
            print(f"{flag:8} {text!r:20} js={js} py={py}")
        browser.close()


if __name__ == "__main__":
    main()
