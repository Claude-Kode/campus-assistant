#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""OCR 子进程入口: 对单张图片执行 RapidOCR 并输出 JSON.

单独作为子进程运行, 避免 OCR 依赖和 bridge 主进程环境互相影响.
用法:
    python ocr_worker.py <image_path>
输出:
    {"ok": true, "text": "...", "lines": [{"text": "...", "score": 0.99}, ...]}
"""

from __future__ import annotations

import json
import sys


def main() -> int:
    if len(sys.argv) < 2:
        print(json.dumps({"ok": False, "error": "missing image path"}, ensure_ascii=False))
        return 2
    image_path = sys.argv[1]
    try:
        from rapidocr_onnxruntime import RapidOCR
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"import failed: {exc}"}, ensure_ascii=False))
        return 1
    try:
        ocr = RapidOCR()
        result, _ = ocr(image_path)
        lines = []
        for item in result or []:
            if len(item) >= 2:
                text = str(item[1]).strip()
                score = float(item[2]) if len(item) >= 3 else None
                if text:
                    lines.append({"text": text, "score": score})
        print(
            json.dumps(
                {
                    "ok": True,
                    "text": " ".join(x["text"] for x in lines).strip(),
                    "lines": lines,
                },
                ensure_ascii=False,
            )
        )
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
