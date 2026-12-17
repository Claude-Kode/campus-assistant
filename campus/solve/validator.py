#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""答案解析, 本地修复与结构校验.

AI 只负责给出答案内容, 格式容错和合法性判断全部在这里完成:
    - 选择题: 字母规范化, 选项原文反查字母, 去重排序, 范围校验
    - 判断题: 对/错/正确/错误 映射到选项
    - 填空题: 多空数量校验, 分隔符本地拆分
    - 问答题: 清理代码块围栏, 多段自动合并为完整文本
"""

from __future__ import annotations

import re
from typing import Any

CHOICE_KINDS = {"single", "multiple", "judge"}
TEXT_KINDS = {"fill", "essay", "unknown"}

JUDGE_TRUE = {"对", "正确", "是", "√", "✓", "t", "true", "yes", "y"}
JUDGE_FALSE = {"错", "错误", "否", "×", "✗", "x", "f", "false", "no", "n"}


def _clean_str(value: Any) -> str:
    if value is None:
        return ""
    return str(value).strip()


def _strip_code_fence(text: str) -> str:
    s = text.strip()
    if s.startswith("```") and s.endswith("```"):
        lines = s.splitlines()
        if len(lines) >= 2:
            s = "\n".join(lines[1:-1]).strip()
    return s


def _compact_compare(text: str) -> str:
    s = _strip_code_fence(str(text or ""))
    s = re.sub(r"\s+", "", s)
    return s.strip(".,:;!?()[]{}").lower()


def _looks_like_option_prefix(item: str) -> str | None:
    m = re.match(r"^\s*([A-Za-z])\s*(?:[.．、:：\)]|$)", item)
    if m:
        return m.group(1).upper()
    return None


def _map_item_to_letter(
    item: Any,
    options_text: list[str],
    options_raw: list[str],
) -> list[str]:
    """把一个答案项映射成选项字母列表, 支持多字母字符串和选项原文."""
    if item is None:
        return []
    if isinstance(item, list):
        out: list[str] = []
        for sub in item:
            out.extend(_map_item_to_letter(sub, options_text, options_raw))
        return out
    s = _clean_str(item)
    if not s:
        return []

    # 纯字母组合, 如 AB 或 A,C
    if re.fullmatch(r"[A-Za-z](?:[\s,，、;；/|]+[A-Za-z])*", s) or re.fullmatch(r"[A-Za-z]{1,6}", s):
        letters = re.findall(r"[A-Za-z]", s)
        valid = []
        for ch in letters:
            idx = ord(ch.upper()) - ord("A")
            n = max(len(options_text), len(options_raw))
            if 0 <= idx < n:
                valid.append(ch.upper())
        if valid:
            return valid

    prefix = _looks_like_option_prefix(s)
    if prefix:
        idx = ord(prefix) - ord("A")
        n = max(len(options_text), len(options_raw))
        if 0 <= idx < n:
            return [prefix]

    target = _compact_compare(s)
    if target:
        for idx, text in enumerate(options_text):
            if _compact_compare(text) == target:
                return [chr(ord("A") + idx)]
        for idx, text in enumerate(options_raw):
            if _compact_compare(text) == target:
                return [chr(ord("A") + idx)]

    # 判断题 token 兜底
    low = s.strip().lower()
    if low in JUDGE_TRUE or low in JUDGE_FALSE:
        for idx, text in enumerate(options_text):
            opt = text.strip().lower()
            if (low in JUDGE_TRUE and any(t == opt or opt.startswith(t) for t in JUDGE_TRUE)) or (
                low in JUDGE_FALSE and any(t == opt or opt.startswith(t) for t in JUDGE_FALSE)
            ):
                return [chr(ord("A") + idx)]
    return []


def _extract_choice_letters(obj: dict[str, Any], options_text: list[str], options_raw: list[str]) -> list[str]:
    raw = None
    for key in ("answerLetters", "letters", "answer", "answers", "values"):
        if obj.get(key) not in (None, "", []):
            raw = obj.get(key)
            break
    if raw is None:
        return []
    items = raw if isinstance(raw, list) else [raw]
    letters: list[str] = []
    for item in items:
        letters.extend(_map_item_to_letter(item, options_text, options_raw))
    return letters


def _extract_text_values(obj: dict[str, Any]) -> list[str]:
    raw = None
    for key in ("answers", "answer", "values", "textValues"):
        if obj.get(key) is not None:
            raw = obj.get(key)
            break
    if raw is None:
        return []
    items = raw if isinstance(raw, list) else [raw]
    values: list[str] = []
    for item in items:
        if item is None:
            continue
        values.append(_strip_code_fence(str(item)))
    return values


def parse_and_validate(obj: dict[str, Any], normalized: dict[str, Any]) -> dict[str, Any]:
    """解析 AI 返回对象并结合归一化题目做本地修复和校验.

    返回 canonical 结构:
        kind, letters, text_values, values, errors, repaired, raw
    """
    kind = str(normalized.get("kind") or "unknown")
    options_text = list(normalized.get("options_text") or [])
    options_raw = list(normalized.get("raw_options") or [])
    blank_count = normalized.get("blank_count")
    errors: list[str] = []
    repaired: list[str] = []
    letters: list[str] = []
    text_values: list[str] = []

    if kind in CHOICE_KINDS:
        raw_letters = _extract_choice_letters(obj, options_text, options_raw)
        normalized_letters: list[str] = []
        for ch in raw_letters:
            if ch not in normalized_letters:
                normalized_letters.append(ch)
            else:
                repaired.append(f"重复字母 {ch} 已去重")
        if raw_letters != normalized_letters:
            pass
        if kind in ("single", "judge"):
            if len(normalized_letters) > 1:
                errors.append(f"单选题返回了多个选项: {''.join(normalized_letters)}")
            elif not normalized_letters:
                errors.append("未解析到有效选项字母")
        else:
            if not normalized_letters:
                errors.append("未解析到有效选项字母")
        valid_letters: list[str] = []
        option_total = max(len(options_text), len(options_raw))
        for ch in normalized_letters:
            idx = ord(ch) - ord("A")
            if 0 <= idx < option_total:
                valid_letters.append(ch)
            else:
                errors.append(f"选项字母越界: {ch}")
        sorted_letters = sorted(valid_letters)
        if sorted_letters != valid_letters and len(valid_letters) > 1:
            repaired.append("多选字母已按顺序整理")
        letters = sorted_letters
        values: list[str] = []
        for ch in letters:
            idx = ord(ch) - ord("A")
            if idx < len(options_raw):
                values.append(options_raw[idx])
            elif idx < len(options_text):
                values.append(options_text[idx])
    else:
        values = [v for v in _extract_text_values(obj) if str(v).strip() != ""]
        if kind == "essay":
            if len(values) > 1:
                values = ["\n".join(values)]
                repaired.append("问答题多段答案已合并为单个文本块")
        elif kind == "fill":
            # 单空或明确多空时做本地分隔符拆分
            if len(values) == 1 and (
                "#@#" in values[0] or "|||" in values[0]
            ):
                parts = re.split(r"#@#|\|\|\|", values[0])
                values = [p.strip() for p in parts]
                repaired.append("填空题单段答案已按分隔符拆分")
            if blank_count == 1 and len(values) > 1:
                values = ["\n".join(values)]
                repaired.append("单空填空题多段答案已合并")
        text_values = [str(v).strip() for v in values]
        values = text_values
        if not text_values:
            errors.append("文本答案为空")
        if blank_count and kind == "fill" and len(text_values) != blank_count:
            errors.append(f"空数不匹配: 需要 {blank_count} 个答案, 实际 {len(text_values)} 个")
        if kind == "judge":
            pass

    # 判断题无选项但返回文字时, 作为文本答案保留
    if kind == "judge" and not options_text and not options_raw:
        raw_answers = _extract_text_values(obj)
        if raw_answers:
            letters = []
            text_values = raw_answers
            values = raw_answers
            errors = [e for e in errors if "未解析到有效选项字母" not in e]

    return {
        "kind": kind,
        "type_name": normalized.get("type_name"),
        "letters": letters,
        "text_values": text_values,
        "values": values,
        "errors": errors,
        "repaired": repaired,
        "raw": obj,
    }


def is_valid(result: dict[str, Any]) -> bool:
    return not result.get("errors")
