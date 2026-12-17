"""智慧树登录态维护.

智慧树登录用学号 + 密码, 提交后可能弹滑块验证. 滑块属于人机校验,
脚本不代拖, 只负责把表单填好并等人完成, 然后导出 storage_state 给采集器复用.
"""

from __future__ import annotations

import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from campus import credentials
from campus import settings
from campus.config import AUTH_DIR, DATA_DIR

ROOT = settings.url("zhihuishu")
PROFILE = AUTH_DIR / "zhihuishu"
STATE = PROFILE / "state.json"
SHOTS = DATA_DIR / "raw" / "zhs_login"

_CREDS = credentials.get("zhihuishu")
STUDENT_ID = _CREDS["student_id"]
PASSWORD = _CREDS["password"]
SCHOOL = str(_CREDS.get("school") or settings.value("zhihuishu", "school") or "")

LOGIN_FORM = ".el-form-item.school"


def shot(page, name: str) -> None:
    try:
        SHOTS.mkdir(parents=True, exist_ok=True)
        page.screenshot(path=str(SHOTS / f"{name}.png"))
        print("shot", name, flush=True)
    except Exception:
        pass


def step(name: str):
    """装饰器: 单步失败不影响后续步骤, 并打印原因."""

    def wrapper(fn):
        def run(page):
            try:
                fn(page)
                print("ok", name, flush=True)
                return True
            except Exception as exc:
                print(f"fail {name}: {type(exc).__name__}: {str(exc)[:100]}", flush=True)
                return False

        return run

    return wrapper


def _is_login_page(page) -> bool:
    """判断当前页面是否仍是登录页 (账号登录 / 学号登录 tab 都算)."""
    try:
        url = page.url or ""
        if settings.host("zhihuishu_login") in url or "passport.zhihuishu.com" in url:
            return True
        if page.locator(LOGIN_FORM).count() > 0:
            return True
        if page.locator(
            "input[placeholder*='学号'], input[placeholder*='密码'], input[placeholder*='手机号']"
        ).count() > 0:
            return True
        if page.get_by_text("学号登录", exact=True).count() > 0 and page.get_by_text("账号登录", exact=True).count() > 0:
            return True
    except Exception:
        return True
    return False


@step("tab")
def _tab(page) -> None:
    loc = page.get_by_role("tab", name="学号登录")
    if loc.count() > 0:
        loc.first.click(timeout=5000)
    else:
        page.get_by_text("学号登录", exact=True).first.click(timeout=5000)
    page.wait_for_timeout(500)


@step("school")
def _school(page) -> None:
    page.locator(f"{LOGIN_FORM} .el-select__wrapper").first.click(timeout=6000)
    page.wait_for_timeout(700)
    page.locator(f"{LOGIN_FORM} input.el-select__input").first.fill(SCHOOL)
    page.wait_for_timeout(1500)
    page.get_by_role("option", name=SCHOOL, exact=False).first.click(timeout=6000)
    page.wait_for_timeout(400)


@step("account")
def _account(page) -> None:
    page.get_by_placeholder("请输入您的学号").fill(STUDENT_ID)
    page.get_by_placeholder("请输入密码").fill(PASSWORD)


AGREE_LABELS = (
    "同意并继续", "同意并登录", "同意并进入", "我同意并继续", "我同意",
    "同意", "确定", "我知道了", "继续访问",
)


def _is_checked(box) -> bool:
    """判断 Element Plus 协议复选框是否已勾选."""
    try:
        return bool(
            box.evaluate(
                """el => {
                  if (el.classList && el.classList.contains('is-checked')) return true;
                  const input = el.querySelector('input[type="checkbox"]');
                  return !!(input && input.checked);
                }"""
            )
        )
    except Exception:
        return False


@step("agree")
def _agree(page) -> None:
    """勾选隐私协议复选框. 已勾选时不再点击, 避免把它又切回未勾选."""
    box = page.locator("label.privacy-checkbox").first
    if box.count() == 0:
        box = page.locator(".el-checkbox").first
    if box.count() == 0:
        raise RuntimeError("找不到协议复选框")
    try:
        box.scroll_into_view_if_needed(timeout=2000)
    except Exception:
        pass
    if _is_checked(box):
        print("agree: 已经勾选, 不重复点击", flush=True)
        return
    box.click(timeout=4000)
    page.wait_for_timeout(300)
    if not _is_checked(box):
        inner = box.locator(".el-checkbox__inner").first
        if inner.count():
            inner.click(timeout=3000)
            page.wait_for_timeout(300)
    if not _is_checked(box):
        raise RuntimeError("协议复选框未勾选成功")
    print("agree: 已勾选", flush=True)


def _click_agree_text(page, scope: str | None = None) -> str | None:
    """在页面 (或指定的弹窗容器) 中找并点击同意类按钮, 返回点击到的文本."""
    try:
        clicked = page.evaluate(
            """({labels, scope}) => {
              const roots = scope ? [...document.querySelectorAll(scope)] : [document];
              const visible = el => {
                const r = el.getBoundingClientRect();
                const s = window.getComputedStyle(el);
                return r.width > 20 && r.height > 12 && s.display !== 'none'
                  && s.visibility !== 'hidden' && s.opacity !== '0';
              };
              for (const root of roots) {
                if (!root) continue;
                for (const el of [...root.querySelectorAll('button, a, div, span')]) {
                  const t = (el.innerText || el.textContent || '').trim();
                  if (!labels.includes(t)) continue;
                  const hasTextChild = [...el.children].some(c => (c.innerText || '').trim());
                  if (hasTextChild) continue;
                  if (!visible(el)) continue;
                  el.click();
                  return t;
                }
              }
              return null;
            }""",
            {"labels": list(AGREE_LABELS), "scope": scope},
        )
    except Exception:
        return None
    return str(clicked) if clicked else None


def _handle_agreement(ctx, page) -> bool:
    """处理登录后弹出的协议窗口 (窗口二).

    窗口二可能是新开的标签页, 也可能主页面里的 el-dialog.
    点同意/关闭后把焦点切回滑块所在的主窗口 (窗口一).
    """
    handled = False
    for other in list(ctx.pages):
        if other is page or other.is_closed():
            continue
        try:
            other.wait_for_load_state("domcontentloaded", timeout=5000)
            other.wait_for_timeout(1200)
            shot(other, "33b_agreement_popup")
            hit = _click_agree_text(other)
            if hit:
                print(f"协议窗口: 已点击 '{hit}'", flush=True)
                other.wait_for_timeout(800)
            else:
                print("协议窗口: 没找到同意按钮, 关闭窗口", flush=True)
            try:
                other.close()
            except Exception:
                pass
            handled = True
        except Exception as exc:
            print(f"协议窗口处理失败: {type(exc).__name__}: {str(exc)[:80]}", flush=True)

    # 主窗口里的协议弹窗: 只在 dialog/overlay 容器里找, 避免误点页面上的协议文字链接
    hit = _click_agree_text(
        page,
        ".el-dialog, .el-message-box, [role='dialog'], .modal, .v-modal + div",
    )
    if hit:
        print(f"主窗口协议弹窗: 已点击 '{hit}'", flush=True)
        page.wait_for_timeout(800)
        handled = True
    if handled:
        try:
            page.bring_to_front()
        except Exception:
            pass
    return handled


@step("submit")
def _submit(page) -> None:
    box = page.evaluate(
        """() => {
          const els = [...document.querySelectorAll('button, div, span, a')].filter(el => {
            const t = (el.innerText || '').trim();
            if (t !== '登录') return false;
            if (el.children.length > 1) return false;
            const r = el.getBoundingClientRect();
            return r.width > 40 && r.height > 20;
          });
          if (!els.length) return null;
          const el = els[els.length - 1];
          const r = el.getBoundingClientRect();
          return {x: r.x + r.width / 2, y: r.y + r.height / 2, tag: el.tagName};
        }"""
    )
    if not box:
        raise RuntimeError("找不到登录按钮")
    page.mouse.click(box["x"], box["y"])


def ensure_login(timeout: int = 900) -> bool:
    """打开窗口登录. 表单由脚本填, 滑块由用户拖. 成功返回 True."""
    PROFILE.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as pw:
        ctx = pw.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE),
            headless=False,
            viewport={"width": 1400, "height": 900},
            locale="zh-CN",
            args=["--disable-blink-features=AutomationControlled"],
            ignore_default_args=["--enable-automation"],
        )
        page = ctx.pages[0] if ctx.pages else ctx.new_page()
        try:
            page.goto(ROOT, wait_until="commit", timeout=90_000)
        except Exception:
            pass
        page.wait_for_timeout(9000)
        page.bring_to_front()
        shot(page, "31_open")

        if not _is_login_page(page):
            print("已经是登录状态", flush=True)
            ctx.storage_state(path=str(STATE))
            ctx.close()
            return True

        print("需要登录: 自动填学号密码, 滑块请手动拖一下", flush=True)
        _tab(page)
        _school(page)
        _account(page)
        _agree(page)
        page.wait_for_timeout(500)
        shot(page, "32_filled")
        _submit(page)
        page.wait_for_timeout(2500)
        _handle_agreement(ctx, page)
        page.wait_for_timeout(1500)
        shot(page, "33_after_submit")

        deadline = time.time() + timeout
        ok = False
        while time.time() < deadline:
            page.wait_for_timeout(1500)
            try:
                # 登录后可能弹出协议窗口二, 焦点被抢走, 滑块还在主窗口 (窗口一).
                other_pages = [p for p in ctx.pages if p is not page and not p.is_closed()]
                has_dialog = page.locator(
                    ".el-dialog:visible, .el-message-box:visible, [role='dialog']:visible"
                ).count() > 0
                if other_pages or has_dialog:
                    _handle_agreement(ctx, page)
                if page.locator(LOGIN_FORM).count() == 0:
                    page.wait_for_timeout(3000)
                    if page.locator(LOGIN_FORM).count() == 0:
                        ok = True
                        break
            except Exception:
                pass

        if ok:
            ctx.storage_state(path=str(STATE))
            print(f"登录成功, 登录态已保存: {STATE}", flush=True)
        else:
            shot(page, "34_timeout")
            print("等待超时, 登录未完成", flush=True)

        page.wait_for_timeout(1000)
        ctx.close()
        return ok
