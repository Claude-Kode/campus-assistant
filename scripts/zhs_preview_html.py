"""把导出的题目 HTML 渲染成截图, 检查公式图片是否正常."""

import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

_PROJECT = Path(__file__).resolve().parent.parent
if str(_PROJECT) not in sys.path:
    sys.path.insert(0, str(_PROJECT))
from campus import settings
from campus.config import DATA_DIR

OUT = DATA_DIR / "out" / str(settings.value("zhihuishu", "out_dir") or "zhihuishu")
HTML = OUT / "index.html"

with sync_playwright() as pw:
    b = pw.chromium.launch(headless=True)
    page = b.new_page(viewport={"width": 1000, "height": 1400})
    page.goto(HTML.as_uri(), wait_until="networkidle", timeout=120_000)
    page.wait_for_timeout(3000)
    page.screenshot(path=str(OUT / "preview_top.png"), full_page=False)
    page.evaluate("window.scrollTo(0, document.body.scrollHeight * 0.35)")
    page.wait_for_timeout(1500)
    page.screenshot(path=str(OUT / "preview_mid.png"), full_page=False)
    print("已存截图:", OUT / "preview_top.png", OUT / "preview_mid.png")
    b.close()
