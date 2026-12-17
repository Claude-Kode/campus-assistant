"""CAS 登录页第二轮检查: 短信表单位置 + 钉钉二维码尺寸/裁剪原因."""

from __future__ import annotations

import json
from pathlib import Path

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "raw" / "cas_inspect"
OUT.mkdir(parents=True, exist_ok=True)

URL = "https://cas.swust.edu.cn/authserver/login?service=https%3A%2F%2Fjwxt.swust.edu.cn%2Fsso%2Fzfiotlogin"


def chain(el_handle) -> str:
    return el_handle.evaluate(
        """
        el => {
          const out = [];
          let n = el;
          for (let i = 0; i < 6 && n; i++) {
            const s = getComputedStyle(n);
            const r = n.getBoundingClientRect();
            out.push({
              tag: n.tagName,
              id: n.id || null,
              cls: (n.className || '').toString().slice(0, 50),
              display: s.display,
              visibility: s.visibility,
              overflow: s.overflow,
              rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)],
            });
            n = n.parentElement;
          }
          return out;
        }
        """
    )


with sync_playwright() as pw:
    browser = pw.chromium.launch(headless=True)
    ctx = browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
    page = ctx.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
    page.wait_for_timeout(4000)

    print("=== 短信表单 ===")
    info = page.evaluate(
        """
        () => {
          const out = {};
          const phone = document.querySelector('#phone');
          const code = document.querySelector('#dynamicCode');
          out.phone_exists = !!phone;
          out.code_exists = !!code;
          if (phone) {
            const f = phone.closest('form');
            out.form_html = f ? f.outerHTML.slice(0, 1500) : null;
            let n = phone, arr = [];
            for (let i = 0; i < 8 && n; i++) {
              const s = getComputedStyle(n);
              const r = n.getBoundingClientRect();
              arr.push({tag: n.tagName, id: n.id, cls: (n.className||'').toString().slice(0,50),
                        display: s.display, visibility: s.visibility, rect: [Math.round(r.width), Math.round(r.height)]});
              n = n.parentElement;
            }
            out.phone_chain = arr;
          }
          const hits = [];
          document.querySelectorAll('*').forEach(el => {
            const t = (el.innerText || '').trim();
            if (t && t.length < 12 && /账号登录|短信登录|手机号登录|验证码登录|密码登录/.test(t)) {
              const r = el.getBoundingClientRect();
              hits.push({tag: el.tagName, text: t, cls: (el.className||'').toString().slice(0,50),
                         rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)]});
            }
          });
          out.login_tabs = hits;
          return out;
        }
        """
    )
    print(json.dumps(info, ensure_ascii=False, indent=2)[:3000])

    print("\n=== 点钉钉登录 ===")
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
    print("clicked:", clicked)
    page.wait_for_timeout(4000)
    print("URL:", page.url)

    qr = page.evaluate(
        """
        () => {
          const items = [];
          document.querySelectorAll('img, canvas, svg').forEach(el => {
            const r = el.getBoundingClientRect();
            if (r.width < 40 || r.height < 40) return;
            const s = getComputedStyle(el);
            const p = el.parentElement;
            const ps = p ? getComputedStyle(p) : null;
            const pr = p ? p.getBoundingClientRect() : null;
            items.push({
              tag: el.tagName,
              src: el.tagName === 'IMG' ? (el.src || '').slice(0, 200) : null,
              rect: [Math.round(r.x), Math.round(r.y), Math.round(r.width), Math.round(r.height)],
              natural: el.tagName === 'IMG' ? [el.naturalWidth, el.naturalHeight] : [el.width, el.height],
              transform: s.transform,
              zoom: s.zoom,
              objectFit: s.objectFit,
              parent: p ? {tag: p.tagName, cls: (p.className||'').toString().slice(0,60),
                            overflow: ps.overflow, w: Math.round(pr.width), h: Math.round(pr.height)} : null,
            });
          });
          return items;
        }
        """
    )
    print("\n二维码候选:")
    for item in qr:
        print(" ", json.dumps(item, ensure_ascii=False))

    # 取二维码图片/画布
    data_url = page.evaluate(
        """
        () => {
          const c = document.querySelector('canvas');
          if (c && c.width > 50) return c.toDataURL('image/png');
          const imgs = [...document.querySelectorAll('img')].filter(i => i.width > 100 && i.height > 100);
          return imgs.length ? imgs[imgs.length-1].src : null;
        }
        """
    )
    if data_url:
        if data_url.startswith("data:image"):
            import base64
            b64 = data_url.split(",", 1)[1]
            (OUT / "qr_full.png").write_bytes(base64.b64decode(b64))
            print("已保存 canvas 二维码: qr_full.png")
        else:
            print("二维码 img src:", data_url[:200])

    page.screenshot(path=str(OUT / "04_dingtalk_full.png"), full_page=False)
    print(f"截图: {OUT / '04_dingtalk_full.png'}")
    ctx.close()
    browser.close()
