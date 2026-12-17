"""通过 SMTP 邮箱把文件发给自己.

配置在 vault/credentials.json 的 smtp 字段 (参考 examples/credentials.json):
    "smtp": {
      "host": "smtp.qq.com",
      "port": 465,
      "user": "你的邮箱@qq.com",
      "password": "SMTP 授权码",
      "to": "收件邮箱@qq.com"
    }
"""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from pathlib import Path

from campus import credentials

IMAGE_SUFFIXES = {".png": "png", ".jpg": "jpeg", ".jpeg": "jpeg", ".gif": "gif"}


def config() -> dict:
    data = credentials.load()
    cfg = data.get("smtp") or {}
    return {
        "host": cfg.get("host") or "smtp.qq.com",
        "port": int(cfg.get("port") or 465),
        "user": cfg.get("user") or "",
        "password": cfg.get("password") or "",
        "to": cfg.get("to") or "",
    }


def configured() -> bool:
    cfg = config()
    return bool(cfg["user"] and cfg["password"])


def send(
    files: list[str | Path],
    subject: str = "",
    body: str = "",
    to: str | None = None,
) -> str:
    cfg = config()
    if not cfg["user"] or not cfg["password"]:
        raise RuntimeError(
            "还没有配置 SMTP 邮箱: 在 vault/credentials.json 的 smtp 填入 user/password/to"
            " (QQ 邮箱: 设置 -> 账户 -> 开启 POP3/SMTP 服务 -> 生成授权码)"
        )
    if not (to or cfg["to"]):
        raise RuntimeError("还没有配置收件人: 在 vault/credentials.json 的 smtp.to 填入")

    msg = EmailMessage()
    msg["Subject"] = subject or "campus"
    msg["From"] = cfg["user"]
    msg["To"] = to or cfg["to"]
    msg.set_content(body or subject or "")

    for item in files:
        path = Path(item)
        if not path.exists():
            raise FileNotFoundError(path)
        data = path.read_bytes()
        suffix = path.suffix.lower()
        if suffix in IMAGE_SUFFIXES:
            maintype, subtype = "image", IMAGE_SUFFIXES[suffix]
        else:
            maintype, subtype = "application", "octet-stream"
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=path.name)

    with smtplib.SMTP_SSL(cfg["host"], cfg["port"], timeout=30) as server:
        server.login(cfg["user"], cfg["password"])
        server.send_message(msg)

    return to or cfg["to"]
