#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""题目归一化: HTML 清洗, 题型映射, 图片占位符提取.

平台无关的题目结构在进入 prompt 和缓存之前统一走这里,
避免把原始 HTML, 样式和重复空白带入 AI 请求.
"""

from __future__ import annotations

import html
import re
from typing import Any

IMG_SRC_RE = re.compile(r"<img\b[^>]*?src\s*=\s*[\"']([^\"']+)[\"'][^>]*>", re.IGNORECASE)

KIND_ALIASES = {
    "single": "single",
    "单选题": "single",
    "单选": "single",
    "choice": "single",
    "multiple": "multiple",
    "多选题": "multiple",
    "多选": "multiple",
    "judge": "judge",
    "判断题": "judge",
    "判断": "judge",
    "fill": "fill",
    "填空题": "fill",
    "填空题客观题": "fill",
    "填空题主观题": "fill",
    "填空": "fill",
    "essay": "essay",
    "问答题": "essay",
    "简答题": "essay",
    "分析题": "essay",
    "解答题": "essay",
    "计算题": "essay",
    "证明题": "essay",
    "论述题": "essay",
    "名词解释": "essay",
    "翻译": "essay",
    "写作": "essay",
    "编程题": "essay",
    "主观题": "essay",
    "阅读理解": "essay",
    "听力": "essay",
    "组合题": "essay",
    "unknown": "unknown",
    "其他": "unknown",
}

KIND_NAMES = {
    "single": "单选题",
    "multiple": "多选题",
    "judge": "判断题",
    "fill": "填空题",
    "essay": "问答题",
    "unknown": "其他题型",
}

# 兼容旧桥接 API 的 type 语义: 0 单选 / 1 多选 / 2 填空 / 3 判断 / 4 简答
LEGACY_TYPE_TO_KIND = {
    "0": "single",
    "1": "multiple",
    "2": "fill",
    "3": "judge",
    "4": "essay",
    "5": "essay",
    "6": "essay",
    "7": "essay",
    "13": "essay",
    "15": "fill",
    "16": "essay",
    "18": "essay",
    "8": "unknown",
}

ZHIHUISHU_TYPE_TO_KIND = {
    1: "single",
    2: "multiple",
    3: "fill",
    4: "essay",
    5: "essay",
    6: "essay",
    7: "essay",
    12: "essay",
    13: "essay",
    14: "judge",
    15: "fill",
    16: "essay",
    18: "essay",
}


def zhihuishu_kind(qtype: Any) -> str:
    """把智慧树 questionType 数值映射为内部 kind."""
    try:
        num = int(qtype)
    except (TypeError, ValueError):
        return "unknown"
    return ZHIHUISHU_TYPE_TO_KIND.get(num, "unknown")


def normalize_kind(payload: dict[str, Any]) -> tuple[str, str]:
    """返回 (kind, 中文题型名)."""
    explicit = payload.get("kind")
    if explicit:
        key = str(explicit).strip()
        kind = KIND_ALIASES.get(key) or KIND_ALIASES.get(key.lower())
        if kind:
            return kind, KIND_NAMES[kind]

    name_raw = payload.get("questionTypeName") or payload.get("typeName")
    if name_raw:
        key = str(name_raw).strip()
        kind = KIND_ALIASES.get(key) or KIND_ALIASES.get(key.lower())
        if kind:
            return kind, KIND_NAMES[kind]

    raw_type = payload.get("type")
    if raw_type is not None:
        key = str(raw_type).strip()
        if key in KIND_ALIASES:
            kind = KIND_ALIASES[key]
            return kind, KIND_NAMES[kind]
        if key.lower() in KIND_ALIASES:
            kind = KIND_ALIASES[key.lower()]
            return kind, KIND_NAMES[kind]
        if key in LEGACY_TYPE_TO_KIND:
            kind = LEGACY_TYPE_TO_KIND[key]
            return kind, KIND_NAMES[kind]
    return "unknown", KIND_NAMES["unknown"]


def _replace_images(text: str, images: list[str], image_index: dict[str, int], source: str) -> str:
    """把 <img> 替换为 [图N], 同一图片 URL 复用同一个编号."""
    def repl(match: re.Match[str]) -> str:
        url = html.unescape(match.group(1) or "").strip()
        if not url:
            return ""
        if url not in image_index:
            images.append(url)
            image_index[url] = len(images)
        return f"[图{image_index[url]}]"

    return IMG_SRC_RE.sub(repl, text or "")


def clean_html_fragment(text: str) -> str:
    """把 HTML 片段转成纯文本, 保留换行结构."""
    s = IMG_SRC_RE.sub("", text or "")
    s = re.sub(r"<\s*br\s*/?\s*>", "\n", s, flags=re.IGNORECASE)
    s = re.sub(r"</\s*(p|div|li|tr|h[1-6]|section)\s*>", "\n", s, flags=re.IGNORECASE)
    s = re.sub(r"<\s*(p|div|li|tr|h[1-6]|section)\b[^>]*>", "", s, flags=re.IGNORECASE)
    s = re.sub(r"<[^>]+>", " ", s)
    s = html.unescape(s)
    s = s.replace("\u00a0", " ").replace("\u3000", " ")
    s = re.sub(r"[ \t\r\f\v]+", " ", s)
    s = re.sub(r" *\n *", "\n", s)
    s = re.sub(r"\n{2,}", "\n", s)
    return s.strip()


def normalize_text_with_images(
    text: str,
    images: list[str],
    image_index: dict[str, int],
) -> str:
    s = _replace_images(text or "", images, image_index, "question")
    return clean_html_fragment(s)


def normalize_question(payload: dict[str, Any]) -> dict[str, Any]:
    """归一化单道题.

    返回:
        kind: single / multiple / judge / fill / essay / unknown
        type_name: 中文题型名
        stem_text: 纯文本题干, 图片为 [图N]
        options_text: 纯文本选项列表
        images: 图片 URL 列表, 索引与 [图N] 的 N-1 对应
        image_sources: 与 images 对应的来源说明
        raw_stem / raw_options: 原始输入, 供返回原始选项内容时使用
        blank_count: 可选空数, 未提供时为 None
    """
    raw_stem = str(payload.get("stem") or payload.get("title") or "")
    raw_options = payload.get("options") or payload.get("optionsText") or []
    if isinstance(raw_options, str):
        raw_options = [raw_options]
    raw_options = [str(opt) for opt in raw_options]

    images: list[str] = []
    image_index: dict[str, int] = {}
    stem_text = normalize_text_with_images(raw_stem, images, image_index)
    options_text = [
        normalize_text_with_images(opt, images, image_index) for opt in raw_options
    ]

    # 额外附加图片: 已出现在题干或选项中的不重复添加
    extra = payload.get("images") or []
    if isinstance(extra, (str, dict)):
        extra = [extra]
    for item in extra:
        if isinstance(item, dict):
            url = str(item.get("url") or item.get("src") or "").strip()
            source = str(item.get("source") or "额外附加图片")
        else:
            url = str(item or "").strip()
            source = "额外附加图片"
        if not url:
            continue
        if url not in image_index:
            images.append(url)
            image_index[url] = len(images)

    kind, type_name = normalize_kind(payload)
    blank_count = payload.get("blank_count") or payload.get("blanks")
    try:
        blank_count = int(blank_count) if blank_count is not None else None
    except (TypeError, ValueError):
        blank_count = None
    if blank_count is not None and blank_count <= 0:
        blank_count = None

    return {
        "kind": kind,
        "type_name": type_name,
        "stem_text": stem_text,
        "options_text": options_text,
        "images": images,
        "image_sources": ["题目图片"] * len(images),
        "raw_stem": raw_stem,
        "raw_options": raw_options,
        "blank_count": blank_count,
    }
