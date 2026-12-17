"""平台登录态路径与账号信息读取.

原 coursework 项目通过 campus_agent_bridge 跨项目读文件, 合并后统一走这里:
    - 登录态路径: .auth/<platform>/state.json
    - 账号非敏感资料: vault/credentials.json 的平台覆盖字段 (环境变量优先)
"""

from __future__ import annotations

import re
from typing import Any

from campus import credentials
from campus.config import AUTH_DIR

PLATFORM_AUTH_DIRS = {
    "zhihuishu": "zhihuishu",
    "chaoxing": "chaoxing",
    "uplus": "uplus",
    "duifene": "duifene",
    "xuetangx": "xuetangx",
    "atrust": "atrust",
    "swust-atrust": "swust-atrust",
    "jwxt": "jwxt",
    "swust-jwxt": "swust-jwxt",
    "sjjx": "swust-sjjx",
}


def platform_auth_dir(platform: str):
    """返回指定平台在 .auth 下的登录态目录."""
    key = str(platform or "").strip().lower()
    slug = PLATFORM_AUTH_DIRS.get(key, key)
    if not re.fullmatch(r"[a-z0-9_-]+", slug):
        raise ValueError(f"非法平台名: {platform!r}")
    return AUTH_DIR / slug


def platform_state_path(platform: str):
    """返回指定平台的 Playwright storage_state 路径."""
    return platform_auth_dir(platform) / "state.json"


def platform_account_info(platform: str) -> dict[str, Any]:
    """读取指定账号的非敏感资料 (学号/姓名/班级), 不返回密码."""
    try:
        data = credentials.get(str(platform).strip().lower())
    except Exception:
        return {}
    entry: dict[str, Any] = {}
    for src_key, dst_key in (
        ("student_id", "student_no"),
        ("student_no", "student_no"),
        ("name", "name"),
        ("real_name", "name"),
        ("class_name", "class_name"),
    ):
        value = data.get(src_key)
        if value:
            entry[dst_key] = str(value)
    return entry
