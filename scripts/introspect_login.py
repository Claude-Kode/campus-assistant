"""登录页体检: 用无头浏览器打开页面, dump 出所有可见输入框和按钮.

用途: 在写自动登录前, 先搞清楚每个平台到底有哪几个字段、叫什么.

用法:
    uv run python scripts/introspect_login.py <url> [等待秒数]
"""

from __future__ import annotations

import json
import sys

from playwright.sync_api import sync_playwright

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)

DUMP_JS = """
() => {
  const vis = (el) => {
    const r = el.getBoundingClientRect();
    const s = getComputedStyle(el);
    return r.width > 0 && r.height > 0 && s.visibility !== 'hidden' && s.display !== 'none';
  };
  const inputs = [...document.querySelectorAll('input, textarea')]
    .filter(vis)
    .map(el => ({
      tag: el.tagName.toLowerCase(),
      type: el.type || '',
      id: el.id || '',
      name: el.name || '',
      placeholder: el.placeholder || '',
      cls: (el.className || '').toString().slice(0, 60),
    }));
  const buttons = [...document.querySelectorAll('button, input[type=submit], a[role=button], .btn, [class*=login]')]
    .filter(vis)
    .slice(0, 12)
    .map(el => ({
      tag: el.tagName.toLowerCase(),
      id: el.id || '',
      text: (el.innerText || el.value || '').trim().slice(0, 24),
      cls: (el.className || '').toString().slice(0, 50),
    }));
  const captcha = [...document.querySelectorAll('img, canvas, div')]
    .filter(el => /captcha|verify|vcode|slider|slide|nc_/i.test((el.id || '') + (el.className || '').toString()))
    .slice(0, 8)
    .map(el => ({ tag: el.tagName.toLowerCase(), id: el.id || '', cls: (el.className || '').toString().slice(0, 50) }));
  return { url: location.href, title: document.title, inputs, buttons, captcha };
}
"""


def main() -> None:
    url = sys.argv[1]
    wait = float(sys.argv[2]) if len(sys.argv) > 2 else 6.0
    click_text = None
    for i, arg in enumerate(sys.argv):
        if arg == "--click" and i + 1 < len(sys.argv):
            click_text = sys.argv[i + 1]

    with sync_playwright() as pw:
        browser = pw.chromium.launch(
            headless=True,
            args=["--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
        ctx = browser.new_context(
            user_agent=UA,
            viewport={"width": 1440, "height": 900},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
        )
        page = ctx.new_page()
        try:
            page.goto(url, wait_until="domcontentloaded", timeout=45_000)
        except Exception as exc:
            print(f"导航异常: {type(exc).__name__}: {exc}")
        page.wait_for_timeout(int(wait * 1000))

        if click_text:
            try:
                page.click(f"text={click_text}", timeout=8000)
                page.wait_for_timeout(1500)
                print(f"已点击: {click_text}")
            except Exception as exc:
                print(f"点击 {click_text!r} 失败: {type(exc).__name__}")

        info = page.evaluate(DUMP_JS)
        print(f"URL:   {info['url']}")
        print(f"TITLE: {info['title']}")
        print(f"\n输入框 ({len(info['inputs'])}):")
        for item in info["inputs"]:
            print(
                f"  <{item['tag']} type={item['type']:<9} id={item['id']:<18} "
                f"name={item['name']:<16} ph={item['placeholder'][:18]}"
            )
        print(f"\n按钮 ({len(info['buttons'])}):")
        for item in info["buttons"]:
            print(f"  <{item['tag']} id={item['id']:<16} class={item['cls'][:24]:<24} text={item['text']}")
        print(f"\n疑似验证码 ({len(info['captcha'])}):")
        for item in info["captcha"]:
            print(f"  <{item['tag']} id={item['id']} class={item['cls']}")

        print("\n--- 完整 JSON ---")
        print(json.dumps(info, ensure_ascii=False)[:1500])
        browser.close()


if __name__ == "__main__":
    main()
