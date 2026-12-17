"""调试: 把智慧树登录页的 DOM 落盘, 方便找学校下拉的真实结构."""

from __future__ import annotations

import json
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

_PROJECT = Path(__file__).resolve().parent.parent
if str(_PROJECT) not in sys.path:
    sys.path.insert(0, str(_PROJECT))
from campus import settings
from campus.config import AUTH_DIR, DATA_DIR, RAW_DIR

ROOT = settings.url("zhihuishu")
PROFILE = AUTH_DIR / "zhihuishu"
OUT = RAW_DIR
OUT.mkdir(parents=True, exist_ok=True)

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
        print("goto", type(exc).__name__)
    page.wait_for_timeout(9000)
    print("URL", page.url, flush=True)
    (OUT / "zhs_login_dom.html").write_text(page.content(), encoding="utf-8")
    print("frames", [f.url for f in page.frames], flush=True)
    page.wait_for_timeout(600_000)
    ctx.close()
