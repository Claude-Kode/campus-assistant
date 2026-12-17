"""统一读取凭据, 不把账号密码写进源码.

来源: vault/credentials.json (gitignore, 只在本机)
结构:
    {
      "student_id": "...",
      "phone": "...",
      "password": "...",
      "platforms": {
        "uplus": {"password": "..."}      # 某平台密码不同时覆盖
      }
    }
环境变量可覆盖: CAMPUS_STUDENT_ID / CAMPUS_PHONE / CAMPUS_PASSWORD
"""

from __future__ import annotations

import json
import os

from campus.config import VAULT_DIR

PATH = VAULT_DIR / "credentials.json"


def load() -> dict:
    if not PATH.exists():
        raise RuntimeError(
            f"缺少凭据文件 {PATH}. 复制一份模板并填入账号密码, 或设置环境变量 CAMPUS_PHONE / CAMPUS_PASSWORD."
        )
    return json.loads(PATH.read_text(encoding="utf-8"))


def get(platform: str) -> dict:
    """返回 {student_id, phone, password}, 平台级字段优先."""
    data = load()
    base = {
        "student_id": os.environ.get("CAMPUS_STUDENT_ID") or data.get("student_id") or "",
        "phone": os.environ.get("CAMPUS_PHONE") or data.get("phone") or "",
        "password": os.environ.get("CAMPUS_PASSWORD") or data.get("password") or "",
    }
    base.update(data.get("platforms", {}).get(platform, {}))
    return base
