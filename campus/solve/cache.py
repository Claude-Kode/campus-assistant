#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AI 答案缓存与图片缓存.

缓存 key 由归一化题干, 选项, 图片内容哈希, 模型和提示词版本共同决定.
图片按 URL 哈希缓存到本地, 缓存 key 使用图片实际内容哈希.
"""

from __future__ import annotations

import base64
import hashlib
import json
import os
import tempfile
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from campus import settings
from campus.config import DATA_DIR

CACHE_DIR = DATA_DIR / "cache"
ANSWER_CACHE_DIR = CACHE_DIR / "answers"
IMAGE_CACHE_DIR = CACHE_DIR / "images"
OCR_CACHE_DIR = CACHE_DIR / "ocr"

CACHE_SCHEMA_VERSION = "1"

IMAGE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
    ),
    "Referer": settings.url("zhihuishu_exam"),
}

IMAGE_EXTS = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes((text or "").encode("utf-8"))


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def guess_image_ext(url: str) -> str:
    low = (url or "").lower().split("?")[0]
    if low.startswith("data:image/"):
        mime = low.split(";")[0]
        ext = "." + mime.split("/")[-1]
        if ext == ".jpeg":
            ext = ".jpg"
        return ext if ext in IMAGE_EXTS else ".png"
    for ext in IMAGE_EXTS:
        if low.endswith(ext):
            return ".png" if ext == ".jpeg" else ext
    return ".png"


def _download_bytes(url: str, timeout: int = 30) -> bytes:
    if url.startswith("data:image/"):
        header, _, b64 = url.partition(",")
        return base64.b64decode(b64)
    req = urllib.request.Request(url, headers=IMAGE_HEADERS)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_image_to_cache(url: str, timeout: int = 30) -> dict[str, Any]:
    """下载图片到本地缓存并返回内容哈希.

    返回:
        ok: 是否成功取得图片内容
        path: 本地文件路径, 失败时为 None
        sha256: 内容哈希, 失败时为 missing:<url哈希> 保证缓存 key 仍然稳定
        cached: 是否命中本地图片缓存
        error: 失败原因
    """
    url_hash = sha256_text(url)
    ext = guess_image_ext(url)
    path = IMAGE_CACHE_DIR / url_hash[:2] / f"{url_hash}{ext}"
    if path.exists() and path.stat().st_size > 0:
        return {
            "ok": True,
            "path": str(path),
            "sha256": sha256_file(path),
            "cached": True,
            "url": url,
            "error": None,
        }
    try:
        data = _download_bytes(url, timeout=timeout)
        if not data:
            raise ValueError("空响应")
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".part")
        tmp.write_bytes(data)
        os.replace(tmp, path)
        return {
            "ok": True,
            "path": str(path),
            "sha256": sha256_bytes(data),
            "cached": False,
            "url": url,
            "error": None,
        }
    except Exception as exc:
        return {
            "ok": False,
            "path": None,
            "sha256": "missing:" + url_hash,
            "cached": False,
            "url": url,
            "error": str(exc),
        }


def build_cache_key(
    normalized: dict[str, Any],
    image_hashes: list[str],
    model: str,
    prompt_version: str,
) -> str:
    """计算题目答案缓存 key."""
    payload = {
        "schema": CACHE_SCHEMA_VERSION,
        "prompt_version": prompt_version,
        "model": model,
        "kind": normalized.get("kind"),
        "stem": normalized.get("stem_text") or "",
        "options": normalized.get("options_text") or [],
        "images": image_hashes or [],
        "blank_count": normalized.get("blank_count"),
    }
    encoded = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    return sha256_text(encoded)


def answer_cache_path(key: str) -> Path:
    return ANSWER_CACHE_DIR / key[:2] / f"{key}.json"


def get_cached_answer(key: str) -> dict[str, Any] | None:
    path = answer_cache_path(key)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict):
        return None
    if data.get("cache_key") != key:
        return None
    return data


def set_cached_answer(key: str, record: dict[str, Any]) -> Path:
    path = answer_cache_path(key)
    payload = dict(record)
    payload["cache_key"] = key
    payload.setdefault("created_at", datetime.now().isoformat(timespec="seconds"))
    payload["schema"] = CACHE_SCHEMA_VERSION
    atomic_write_json(path, payload)
    return path


def cache_dir_stats(directory: Path) -> dict[str, Any]:
    if not directory.exists():
        return {"path": str(directory), "files": 0, "bytes": 0}
    files = [p for p in directory.rglob("*") if p.is_file()]
    return {
        "path": str(directory),
        "files": len(files),
        "bytes": sum(p.stat().st_size for p in files),
    }
