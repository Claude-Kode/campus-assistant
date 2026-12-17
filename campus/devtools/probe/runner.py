"""探测会话: 起浏览器, 挂记录器, 你手动操作, 收尾落盘."""

from __future__ import annotations

import json
import time
from datetime import datetime
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError
from playwright.sync_api import sync_playwright

from campus.config import AUTH_DIR, RAW_DIR
from campus.devtools.probe.presets import get_preset
from campus.devtools.probe.recorder import Recorder, slug_for


def _keyboard():
    """Windows 上拿 msvcrt 做热键检测; 不可用时返回 None (退化为关窗口结束)."""
    try:
        import msvcrt

        msvcrt.kbhit()
        return msvcrt
    except Exception:
        return None


def _current_page(ctx):
    try:
        pages = ctx.pages
    except PlaywrightError:
        return None
    return pages[-1] if pages else None


def _session_loop(
    ctx,
    rec: Recorder,
    seconds: int | None,
    auto_snapshot: bool,
) -> None:
    kb = _keyboard()

    print("")
    print("  浏览器已打开. 现在手动登录, 并把每个要验证的页面点一遍")
    print("  (实验课列表 / 课程详情 / 作业 / 考试 ...)")
    print("")
    if auto_snapshot:
        print("  每跳转一个页面会自动存一份 DOM 快照")
    if kb:
        print("    按 s  额外保存当前页面快照")
        print("    按 q  结束录制")
    else:
        print("    (无控制台, 直接关闭浏览器窗口即可结束)")
    print("")

    start = time.time()
    last_url: str | None = None

    try:
        while True:
            page = _current_page(ctx)
            if page is None:
                break
            try:
                page.wait_for_timeout(200)
            except PlaywrightError:
                break

            if auto_snapshot:
                try:
                    url = page.url
                except PlaywrightError:
                    url = None
                if url and url.startswith("http") and url != last_url:
                    last_url = url
                    try:
                        page.wait_for_timeout(600)
                    except PlaywrightError:
                        pass
                    path = rec.snapshot(page)
                    if path:
                        print(f"  自动快照: {path.name}", flush=True)

            if seconds and time.time() - start >= seconds:
                break

            if kb is None:
                continue
            try:
                hit = kb.kbhit()
            except Exception:
                kb = None
                continue
            if not hit:
                continue
            ch = kb.getwch().lower()
            if ch == "q":
                break
            if ch == "s":
                path = rec.snapshot(page)
                print(f"  快照: {path}" if path else "  快照失败", flush=True)
    except KeyboardInterrupt:
        pass


def _sanitize_cookies(raw: list[dict]) -> list[dict]:
    """把 storage_state / 自存 cookie 列表规整成 add_cookies 能吃的样子."""
    allowed = {"name", "value", "domain", "path", "expires", "httpOnly", "secure", "sameSite"}
    same_site = {"Strict", "Lax", "None"}
    out: list[dict] = []
    for item in raw:
        if not item.get("name") or item.get("value") is None:
            continue
        cookie = {k: v for k, v in item.items() if k in allowed}
        if not cookie.get("domain"):
            continue
        cookie.setdefault("path", "/")
        cookie.setdefault("expires", -1)
        if cookie.get("sameSite") not in same_site:
            cookie["sameSite"] = "Lax"
        out.append(cookie)
    return out


def _load_state_cookies(path: Path) -> list[dict]:
    data = json.loads(path.read_text(encoding="utf-8"))
    raw = data.get("cookies", []) if isinstance(data, dict) else data
    return _sanitize_cookies(raw)


def run_probe(
    *,
    platform: str,
    url: str | None = None,
    headless: bool = False,
    seconds: int | None = None,
    capture_doc: bool = False,
    only_json: bool = False,
    snapshot: bool = True,
    state: str | None = None,
) -> Path:
    preset = get_preset(platform)
    start = url or (preset.start_url if preset else None)
    if not start:
        hint = preset.hint if preset else ""
        raise SystemExit(f"平台 {platform} 没有默认入口, 请用 --url 指定. {hint}")

    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = RAW_DIR / platform / stamp
    out_dir.mkdir(parents=True, exist_ok=True)

    profile = AUTH_DIR / platform
    profile.mkdir(parents=True, exist_ok=True)

    capture = {"xhr", "fetch"}
    if capture_doc:
        capture.add("document")

    rec = Recorder(out_dir=out_dir, capture=capture, only_json=only_json)

    print(f"[{platform}] 入口: {start}")
    print(f"         输出: {out_dir}")

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(profile),
            headless=headless,
            viewport={"width": 1440, "height": 900},
            locale="zh-CN",
            timezone_id="Asia/Shanghai",
            args=["--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
        try:
            if preset and preset.prep_js:
                ctx.add_init_script(script=preset.prep_js)

            if state:
                state_path = Path(state)
                if not state_path.is_absolute():
                    state_path = Path.cwd() / state_path
                cookies = _load_state_cookies(state_path)
                ctx.add_cookies(cookies)
                print(f"  注入 {len(cookies)} 个 cookie: {state_path}")

            for page in ctx.pages:
                rec.attach(page)
            ctx.on("page", rec.attach)

            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            try:
                page.goto(start, wait_until="domcontentloaded", timeout=60_000)
            except PlaywrightError as exc:
                print(f"  导航警告: {exc}", flush=True)

            _session_loop(ctx, rec, seconds, snapshot)

            try:
                ctx.storage_state(path=str(profile / "state.json"))
            except PlaywrightError:
                pass
        finally:
            try:
                ctx.close()
            except PlaywrightError:
                pass

    return rec.finalize(
        {
            "platform": platform,
            "platform_name": preset.name if preset else platform,
            "start_url": start,
            "headless": headless,
            "capture": sorted(capture),
            "only_json": only_json,
            "auto_snapshot": snapshot,
        }
    )


__all__ = ["run_probe", "slug_for"]
