"""U+ 作业提交 (附件型实验).

流程:
    打开做作业页 -> 选文件上传 -> 等上传完成 -> 点提交作业 -> 确认

默认 dry-run: 只上传附件, 不点提交. 确认无误加 --yes 才真正提交.
"""

from __future__ import annotations

import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from campus.config import AUTH_DIR, DATA_DIR

PROFILE = AUTH_DIR / "uplus"
SHOTS = DATA_DIR / "raw" / "uplus"
SHOTS.mkdir(parents=True, exist_ok=True)

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


def submit(url: str, file_path: str | Path, confirm: bool = False,
           timeout: int = 180) -> bool:
    path = Path(file_path)
    if not path.exists():
        raise FileNotFoundError(path)
    if not PROFILE.exists():
        raise RuntimeError("没有 U+ 登录态, 先跑 campus uplus login")

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE),
            headless=not confirm,
            viewport={"width": 1440, "height": 1000},
            locale="zh-CN",
            user_agent=UA,
            args=["--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        page.goto(url, wait_until="commit", timeout=60_000)
        page.wait_for_timeout(10000)
        page.bring_to_front()

        if "/quc/login" in page.url:
            ctx.close()
            raise RuntimeError("U+ 登录态失效, 先跑 campus uplus login")

        inputs = page.locator("input[type=file]")
        if not inputs.count():
            page.screenshot(path=str(SHOTS / "submit_no_input.png"))
            ctx.close()
            raise RuntimeError("页面没有文件上传控件")

        if not confirm:
            print("dry-run: 页面正常, 找到上传控件; 未上传也未提交", flush=True)
            page.screenshot(path=str(SHOTS / "submit_dryrun.png"))
            page.wait_for_timeout(1200)
            ctx.close()
            return False

        inputs.first.set_input_files(str(path))
        print(f"已选择文件: {path.name}, 等待上传...", flush=True)

        deadline = time.time() + timeout
        uploaded = False
        while time.time() < deadline:
            page.wait_for_timeout(1000)
            try:
                text = page.inner_text("body")
            except Exception:
                continue
            if path.name in text:
                uploaded = True
                break
        page.screenshot(path=str(SHOTS / "submit_uploaded.png"))
        if not uploaded:
            ctx.close()
            raise RuntimeError("等不到上传完成, 见截图 submit_uploaded.png")

        print("上传完成", flush=True)

        # 提交
        try:
            page.get_by_text("提交作业", exact=True).first.click(timeout=8000)
        except Exception as exc:
            ctx.close()
            raise RuntimeError(f"点不到提交作业: {type(exc).__name__}") from exc

        page.wait_for_timeout(1500)
        # 确认弹窗
        for label in ("确定", "确认", "提交"):
            try:
                btn = page.get_by_text(label, exact=True)
                if btn.count() and btn.last.is_visible():
                    btn.last.click(timeout=3000)
                    break
            except Exception:
                pass

        page.wait_for_timeout(5000)
        page.screenshot(path=str(SHOTS / "submit_after.png"))
        print("已提交, 见截图 submit_after.png", flush=True)
        page.wait_for_timeout(1500)
        ctx.close()
        return True
