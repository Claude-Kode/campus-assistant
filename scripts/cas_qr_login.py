"""CAS 扫码登录: 打开统一身份认证, 点钉钉登录, 等扫码, 保存 TGC + jwxt 会话.

用法:
    uv run python scripts/cas_qr_login.py
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from urllib.parse import urlparse

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parent.parent
PROFILE = ROOT / ".auth" / "cas-profile"
CAS_STATE = ROOT / ".auth" / "swust-atrust" / "state.json"
JWXT_STATE = ROOT / ".auth" / "jwxt" / "session.json"

SERVICE = "https://jwxt.swust.edu.cn/sso/zfiotlogin"
URL = f"https://cas.swust.edu.cn/authserver/login?service={SERVICE}"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


def merge_cas_state(cookies: list[dict]) -> None:
    old = {"cookies": [], "origins": []}
    if CAS_STATE.exists():
        try:
            old = json.loads(CAS_STATE.read_text(encoding="utf-8"))
        except Exception:
            pass
    keep = [c for c in old.get("cookies", []) if "cas.swust.edu.cn" not in (c.get("domain") or "")]
    new = [c for c in cookies if "cas.swust.edu.cn" in (c.get("domain") or "")]
    old["cookies"] = keep + new
    old.setdefault("origins", [])
    CAS_STATE.parent.mkdir(parents=True, exist_ok=True)
    CAS_STATE.write_text(json.dumps(old, ensure_ascii=False, indent=2), encoding="utf-8")


def save_jwxt(cookies: list[dict]) -> None:
    jar = [
        {"name": c["name"], "value": c["value"], "domain": c.get("domain", ""), "path": c.get("path", "/")}
        for c in cookies
        if "jwxt.swust.edu.cn" in (c.get("domain") or "") and c.get("value")
    ]
    JWXT_STATE.parent.mkdir(parents=True, exist_ok=True)
    JWXT_STATE.write_text(json.dumps(jar, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"jwxt cookie {len(jar)} 个 -> {JWXT_STATE}")


def main() -> None:
    PROFILE.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE),
            headless=False,
            viewport={"width": 1440, "height": 900},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            user_agent=UA,
            args=["--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(URL, wait_until="domcontentloaded", timeout=60_000)
        page.wait_for_timeout(3500)
        print("落地:", page.url)
        print("标题:", page.title())

        clicked = page.evaluate(
            """
            () => {
              const isVisible = el => {
                const r = el.getBoundingClientRect();
                const s = getComputedStyle(el);
                return r.width > 0 && r.height > 0 && s.display !== 'none' && s.visibility !== 'hidden';
              };
              const els = [...document.querySelectorAll('div,span,button,a,li')].filter(el =>
                isVisible(el) && (el.innerText || '').trim() === '钉钉登录'
              );
              if (!els.length) return null;
              els[0].click();
              return {tag: els[0].tagName, cls: (els[0].className || '').toString().slice(0, 60)};
            }
            """
        )
        print("点击钉钉登录:", clicked)
        page.wait_for_timeout(4000)

        print("当前页面:")
        for p in ctx.pages:
            print("  ", p.url[:140])
        try:
            print("页面文字:", page.inner_text("body")[:500].replace("\n", " | "))
        except Exception:
            pass

        print("\n>>> 请用钉钉扫描窗口里的二维码 (最多等 5 分钟)")
        ok = False
        for _ in range(150):
            page.wait_for_timeout(2000)
            hosts = [urlparse(p.url).netloc for p in ctx.pages]
            if any(h.startswith("jwxt.swust.edu.cn") for h in hosts):
                ok = True
                break

        print("登录结果:", "成功" if ok else "超时")
        cookies = ctx.cookies()
        print("cookie 域:", sorted({c.get("domain", "") for c in cookies}))

        merge_cas_state(cookies)
        print(f"CAS cookie 已合并 -> {CAS_STATE}")

        if ok:
            save_jwxt(cookies)
        else:
            for p in ctx.pages:
                print("页面:", p.url[:140])
                try:
                    p.screenshot(path=str(ROOT / "data" / "raw" / f"cas_login_{int(time.time())}.png"))
                except Exception:
                    pass

        ctx.close()


if __name__ == "__main__":
    main()
