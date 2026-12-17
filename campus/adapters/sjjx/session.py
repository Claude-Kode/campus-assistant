"""会话管理: 登录, 存 cookie, 复用 cookie.

登录契约 (2026-12 对线上页面实测):

    POST /aexp/whichLogin.jsp
      username      = md5(学号)          页面里 hex_md5 之后才提交
      password      = md5(密码)          同上, 明文不出浏览器
      validateCode  = 4 位图形验证码       GET /aexp/ValidateImage?t=随机
      code          = "dologin"          hidden
      productCode   = "aexp"             hidden
      juese         = "2"                学生; 默认是 1(教师), 不传会报"用户名或密码错误"

未登录访问 /aexp/stuIndex.jsp 返回 200 + `<script>window.location="login.jsp"</script>`,
不是 302, 所以登录态判断只能看页面内容.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
from pathlib import Path

import httpx

from campus import settings
from campus.config import AUTH_DIR

BASE_URL = settings.url("sjjx")
APP_PREFIX = "/aexp"

STATE_DIR = AUTH_DIR / "swust-sjjx"
COOKIE_FILE = STATE_DIR / "cookies.json"
CAPTCHA_FILE = STATE_DIR / "captcha.jpg"

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)

_ALERT = re.compile(r"alert\(\s*'([^']*)'\s*\)")
_LOGIN_REDIRECT = "window.location=\"login.jsp\""


def new_client() -> httpx.Client:
    return httpx.Client(
        base_url=BASE_URL,
        timeout=25.0,
        follow_redirects=True,
        headers={
            "User-Agent": UA,
            "Accept-Language": "zh-CN,zh;q=0.9",
            "Referer": f"{BASE_URL}{APP_PREFIX}/login.jsp",
        },
    )


def md5(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def fetch_captcha(client: httpx.Client) -> Path:
    """拉一张验证码存到本地, 并把路径返回给调用方展示."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    resp = client.get(
        f"{APP_PREFIX}/ValidateImage",
        params={"t": f"{random.random():.9f}"},
        headers={"Accept": "image/avif,image/webp,image/apng,image/*,*/*;q=0.8"},
    )
    resp.raise_for_status()
    CAPTCHA_FILE.write_bytes(resp.content)
    return CAPTCHA_FILE


def is_logged_in(client: httpx.Client) -> bool:
    resp = client.get(f"{APP_PREFIX}/stuIndex.jsp")
    if resp.status_code != 200:
        return False
    return _LOGIN_REDIRECT not in resp.text


def extract_alert(html: str) -> str | None:
    match = _ALERT.search(html)
    return match.group(1).strip() if match else None


def login(
    client: httpx.Client,
    *,
    user: str,
    password: str,
    captcha: str,
) -> tuple[bool, str]:
    """执行一次登录. 返回 (成功与否, 说明)."""
    data = {
        "username": md5(user.strip()),
        "password": md5(password),
        "validateCode": captcha.strip(),
        "code": "dologin",
        "productCode": "aexp",
        "juese": "2",
    }
    resp = client.post(f"{APP_PREFIX}/whichLogin.jsp", data=data)

    alert = extract_alert(resp.text)
    if is_logged_in(client):
        return True, "登录成功"
    return False, alert or f"登录失败 (HTTP {resp.status_code})"


def save_cookies(client: httpx.Client) -> Path:
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    jar = client.cookies.jar
    data = [
        {"name": c.name, "value": c.value, "domain": c.domain, "path": c.path}
        for c in jar
        if c.value
    ]
    COOKIE_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return COOKIE_FILE


def restore_cookies(client: httpx.Client) -> bool:
    """把磁盘上的 cookie 灌回客户端, 不判断是否还有效."""
    if not COOKIE_FILE.exists():
        return False
    try:
        data = json.loads(COOKIE_FILE.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return False
    for item in data:
        client.cookies.set(
            item["name"],
            item["value"],
            domain=item.get("domain") or "",
            path=item.get("path") or "/",
        )
    return True


def load_client() -> httpx.Client | None:
    """用上次存下的 cookie 建客户端; 没有 cookie 或已失效则返回 None."""
    client = new_client()
    if not restore_cookies(client):
        return None
    if not is_logged_in(client):
        return None
    return client
