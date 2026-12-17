"""西南科技大学实践教学综合管理系统 (实验课) 采集器."""

from campus.adapters.sjjx.session import (
    BASE_URL,
    CAPTCHA_FILE,
    COOKIE_FILE,
    fetch_captcha,
    is_logged_in,
    load_client,
    login,
    new_client,
    restore_cookies,
    save_cookies,
)

__all__ = [
    "BASE_URL",
    "CAPTCHA_FILE",
    "COOKIE_FILE",
    "fetch_captcha",
    "is_logged_in",
    "load_client",
    "login",
    "new_client",
    "restore_cookies",
    "save_cookies",
]
