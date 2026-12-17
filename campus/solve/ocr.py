#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""图片 OCR 可选缓存.

当前本机通用 RapidOCR 对数学公式图片会丢失分式结构, 因此默认关闭,
只有显式设置 OPENCODE_OCR_ENABLED=1 时才把 OCR 文本用于替代视觉图片.
OCR 结果按图片内容 sha256 缓存, 相同图片只识别一次.

环境变量:
    OPENCODE_OCR_ENABLED  默认 0, 设为 1 启用
    OCR_PYTHON            运行 ocr_worker.py 的 Python 路径, 需已安装 rapidocr_onnxruntime
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

from campus.config import ROOT
from campus.solve.cache import OCR_CACHE_DIR, atomic_write_json

PROJECT_ROOT = Path(__file__).resolve().parent
WORKER = PROJECT_ROOT / "ocr_worker.py"


def _ocr_enabled() -> bool:
    return os.environ.get("OPENCODE_OCR_ENABLED", "0").strip() == "1"


def _find_ocr_python() -> str | None:
    explicit = os.environ.get("OCR_PYTHON", "").strip()
    if explicit:
        return explicit
    candidates = [
        ROOT / ".venv-ocr" / "Scripts" / "python.exe",
        Path(sys.executable),
    ]
    for path in candidates:
        if path.exists():
            return str(path)
    return None


def ocr_cache_path(sha256: str) -> Path:
    return OCR_CACHE_DIR / sha256[:2] / f"{sha256}.json"


def get_cached_ocr_text(sha256: str, path: str | None) -> str | None:
    """返回图片 OCR 文本; 未启用或失败时返回 None, 调用方回退视觉图片."""
    if not _ocr_enabled() or not sha256 or not path:
        return None
    cache_path = ocr_cache_path(sha256)
    if cache_path.exists():
        try:
            data = json.loads(cache_path.read_text(encoding="utf-8"))
            if data.get("ok"):
                return str(data.get("text") or "").strip() or None
            return None
        except Exception:
            pass
    ocr_python = _find_ocr_python()
    if not ocr_python or not Path(path).exists():
        return None
    try:
        proc = subprocess.run(
            [ocr_python, str(WORKER), str(path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=120,
        )
        lines = [ln.strip() for ln in (proc.stdout or "").splitlines() if ln.strip().startswith("{")]
        if not lines:
            data = {"ok": False, "error": (proc.stderr or "").strip()[-300:] or "empty output"}
        else:
            try:
                data = json.loads(lines[-1])
            except Exception as exc:
                data = {"ok": False, "error": f"bad json: {exc}"}
    except Exception as exc:
        data = {"ok": False, "error": str(exc)}
    data["sha256"] = sha256
    data["image"] = path
    try:
        atomic_write_json(cache_path, data)
    except Exception:
        pass
    if data.get("ok"):
        return str(data.get("text") or "").strip() or None
    return None
