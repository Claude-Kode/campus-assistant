"""检查 CAS 登录页的登录方式和二维码渲染问题.

用法:
    uv run python scripts/cas_login_inspect.py
"""

from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "raw" / "cas_inspect"
OUT.mkdir(parents=True, exist_ok=True)

URL = "https://cas.swust.edu.cn/authserver/login?service=https%3A%2F%2Fjwxt.swust.edu.cn%2Fsso%2Fzfiotlogin"


def dump_page(page, tag: str) -> None:
    print(f"\n===== {tag} =====")
    print("URL:", page.url)
    print("viewport:", page.viewport_size, "dpr:", page.evaluate("window.devicePixelRatio"))
    print("zoom:", page.evaluate("getComputedStyle(document.documentElement).zoom"))
    print("文字:", page.inner_text("body")[:700].replace("\n", " | "))

    data = page.evaluate(
        """
        () => {
          const out = {buttons: [], links: [], inputs: [], tabs: []};
          document.querySelectorAll('button, [role=button], .el-button, a').forEach(el => {
            const r = el.getBoundingClientRect();
            const s = getComputedStyle(el);
            if (r.width <= 0 || r.height <= 0 || s.display === 'none' || s.visibility === 'hidden') return;
            const t = (el.innerText || '').trim().slice(0, 40);
            if (!t) return;
            out.buttons.push({tag: el.tagName, text: t, cls: (el.className || '').toString().slice(0, 60)});
          });
          document.querySelectorAll('input').forEach(el => {
            out.inputs.push({type: el.type, name: el.name, ph: el.placeholder, id: el.id,
                             visible: el.getBoundingClientRect().width > 0});
          });
          document.querySelectorAll('[class*=tab], [class*=login]').forEach(el => {
            const t = (el.innerText || '').trim();
            if (t && t.length < 20) out.tabs.push({tag: el.tagName, text: t, cls: (el.className || '').toString().slice(0, 60)});
          });
          return out;
        }
        """
    )
    print("按钮:", json.dumps(data["buttons"][:20], ensure_ascii=False))
    print("输入:", json.dumps(data["inputs"][:20], ensure_ascii=False))
    print("tab:", json.dumps(data["tabs"][:15], ensure_ascii=False))


with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True)
    ctx = browser.new_context(viewport={"width": 1920, "height": 1080}, device_scale_factor=1)
    page = ctx.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(4000)
    dump_page(page, "初始页面")

    # 点右上角"登录"
    clicked_login = page.evaluate(
        """
        () => {
          const els = [...document.querySelectorAll('button,a,div,span')].filter(el => {
            const t = (el.innerText || '').trim();
            const r = el.getBoundingClientRect();
            return t === '登录' && r.width > 0 && r.height > 0;
          });
          if (!els.length) return null;
          els[0].click();
          return els[0].tagName;
        }
        """
    )
    print("\n点击右上角登录:", clicked_login)
    page.wait_for_timeout(2500)
    dump_page(page, "点击登录后")
    page.screenshot(path=str(OUT / "01_login.png"), full_page=False)

    # 找"账号登录"/"短信登录"/"密码登录"
    for label in ("账号登录", "密码登录", "短信登录", "手机号登录"):
        found = page.evaluate(
            """
            (label) => {
              const els = [...document.querySelectorAll('*')].filter(el => {
                const t = (el.innerText || '').trim();
                const r = el.getBoundingClientRect();
                return t === label && r.width > 0 && r.height > 0 && el.children.length === 0;
              });
              if (!els.length) return null;
              els[0].click();
              return els[0].tagName + '.' + (els[0].className || '');
            }
            """,
            label,
        )
        if found:
            print(f"\n找到并点击 {label}: {found}")
            page.wait_for_timeout(2000)
            dump_page(page, f"点击 {label} 后")
            page.screenshot(path=str(OUT / f"02_{label}.png"), full_page=False)
            break

    # 点钉钉登录, 测量二维码
    clicked_dd = page.evaluate(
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
    print("\n点击钉钉登录:", clicked_dd)
    page.wait_for_timeout(3500)

    qr = page.evaluate(
        """
        () => {
          const items = [];
          document.querySelectorAll('img, canvas, svg').forEach(el => {
            const r = el.getBoundingClientRect();
            if (r.width < 30 || r.height < 30) return;
            const s = getComputedStyle(el);
            const p = el.parentElement ? getComputedStyle(el.parentElement) : null;
            items.push({
              tag: el.tagName,
              src: el.tagName === 'IMG' ? (el.src || '').slice(0, 160) : null,
              rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)],
              natural: el.tagName === 'IMG' ? [el.naturalWidth, el.naturalHeight] : [el.width, el.height],
              transform: s.transform,
              zoom: s.zoom,
              objectFit: s.objectFit,
              parentOverflow: p ? p.overflow : null,
              parentRect: el.parentElement ? (() => { const pr = el.parentElement.getBoundingClientRect(); return [Math.round(pr.width), Math.round(pr.height)]; })() : null,
            });
          });
          return items;
        }
        """
    )
    print("\n二维码候选:")
    for item in qr:
        print(" ", json.dumps(item, ensure_ascii=False))

    page.screenshot(path=str(OUT / "03_dingtalk.png"), full_page=False)
    print(f"\n截图: {OUT}")
    ctx.close()
    browser.close()
