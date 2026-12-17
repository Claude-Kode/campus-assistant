#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""把 Markdown 风格文本转换为适合智慧树文本工作台/CKEditor 的纯文本.

智慧树的富文本/文本工作台不会渲染 Markdown, 直接填写会显示原始符号.
本模块在答案写入页面或 docx 前统一清洗:
    - 标题去掉 # 前缀, 并保留为独立段落
    - 加粗/斜体/删除线/行内代码/链接/图片去掉标记
    - Markdown 表格转为 "列名: 值; 列名: 值" 逐行文本
    - 代码围栏去掉, 代码内容整体缩进 4 个空格保留
    - 引用和列表符号规范化, 删除 Markdown 水平线
转换保持幂等, 重复调用结果不变.
"""

from __future__ import annotations

import re

_TABLE_SEP_CELL_RE = re.compile(r"^:?-{1,}:?$")
_BOLD_RE = re.compile(r"(?<![A-Za-z0-9_])\*\*(?=\S)(.+?)(?<=\S)\*\*(?![A-Za-z0-9_])")
_BOLD_UNDERSCORE_RE = re.compile(r"(?<![A-Za-z0-9_])__(?=\S)(.+?)(?<=\S)__(?![A-Za-z0-9_])")
_ITALIC_RE = re.compile(r"(?<![A-Za-z0-9_*])\*(?=[^\s*])([^*\n]+?)(?<=[^\s*])\*(?![A-Za-z0-9_*])")
_STRIKE_RE = re.compile(r"~~(?=\S)(.+?)(?<=\S)~~")
_IMAGE_RE = re.compile(r"!\[([^\]]*)\]\(([^)\n]+)\)")
_LINK_RE = re.compile(r"\[([^\]\n]+)\]\(([^)\n]+)\)")
_INLINE_CODE_RE = re.compile(r"`+([^`\n]+?)`+")
_HTML_BR_RE = re.compile(r"<br\s*/?>", re.IGNORECASE)
_HTML_TAG_RE = re.compile(
    r"</?(?:p|div|span|b|strong|i|em|u|s|del|sup|sub|code|pre|blockquote|"
    r"table|thead|tbody|tr|td|th|ul|ol|li|h[1-6])(?:\s[^>]*)?>",
    re.IGNORECASE,
)


def _split_table_row(line: str) -> list[str]:
    s = line.strip()
    s = s.replace(r"\|", "\x00")
    if s.startswith("|"):
        s = s[1:]
    if s.endswith("|"):
        s = s[:-1]
    return [cell.replace("\x00", "|").strip() for cell in s.split("|")]


def _is_table_line(line: str) -> bool:
    s = line.strip()
    if "|" not in s:
        return False
    return s.startswith("|") or s.endswith("|") or s.count("|") >= 2


def _is_table_sep(line: str) -> bool:
    s = line.strip()
    if "|" not in s or "-" not in s:
        return False
    cells = _split_table_row(s)
    if not cells:
        return False
    return all(cell != "" and _TABLE_SEP_CELL_RE.match(cell) for cell in cells)


def _render_table_block(block: list[str]) -> list[str]:
    """把表格块渲染成每行 "列名: 值; 列名: 值" 的纯文本."""
    rows = [_split_table_row(line) for line in block]
    sep_idx = 0
    for idx, line in enumerate(block):
        if _is_table_sep(line):
            sep_idx = idx
            break
    header = rows[0] if sep_idx > 0 else []
    out: list[str] = []
    for idx, row in enumerate(rows):
        if idx == sep_idx or (idx == 0 and sep_idx > 0):
            continue
        if header and len(header) == len(row) and any(h.strip() for h in header):
            parts = []
            for head, value in zip(header, row):
                if not value:
                    continue
                head = head.strip()
                parts.append(f"{head}: {value}" if head else value)
            if parts:
                out.append("; ".join(parts))
        else:
            vals = [v for v in row if v]
            if vals:
                out.append("; ".join(vals))
    return out


def _clean_inline(line: str) -> str:
    line = _HTML_BR_RE.sub("\n", line)
    line = _HTML_TAG_RE.sub("", line)
    line = _IMAGE_RE.sub(lambda m: f"[图片: {m.group(1)}]" if m.group(1).strip() else "[图片]", line)
    line = _LINK_RE.sub(lambda m: m.group(1).strip() or m.group(2), line)
    line = _INLINE_CODE_RE.sub(r"\1", line)
    line = _BOLD_RE.sub(r"\1", line)
    line = _BOLD_UNDERSCORE_RE.sub(r"\1", line)
    line = _STRIKE_RE.sub(r"\1", line)
    line = _ITALIC_RE.sub(r"\1", line)
    return line


def markdown_to_plain(text: str) -> str:
    """把 Markdown 风格文本转成适合页面填写的纯文本, 幂等."""
    if not text:
        return ""
    raw = str(text).replace("\r\n", "\n").replace("\r", "\n").replace("\ufeff", "")
    lines = raw.split("\n")
    out: list[str] = []
    in_code = False
    i = 0
    while i < len(lines):
        line = lines[i]
        stripped = line.strip()

        fence = re.match(r"^\s{0,3}(`{3,}|~{3,})", line)
        if fence:
            in_code = not in_code
            i += 1
            continue
        if in_code:
            out.append("    " + line if stripped else "")
            i += 1
            continue
        # 已缩进 4 空格或 Tab 的行视为代码/预格式化内容, 原样保留
        if line.startswith("    ") or line.startswith("\t"):
            out.append(line)
            i += 1
            continue

        if _is_table_line(line):
            j = i
            block: list[str] = []
            while j < len(lines):
                lj = lines[j]
                if not lj.strip():
                    break
                if not _is_table_line(lj):
                    break
                block.append(lj)
                j += 1
            if any(_is_table_sep(item) for item in block):
                out.extend(_render_table_block(block))
                i = j
                continue

        if re.fullmatch(r"\s{0,3}([-*_])(?:\s*\1){2,}\s*", line):
            i += 1
            continue

        m = re.match(r"^\s{0,3}#{1,6}\s+(.*?)\s*#*\s*$", line)
        if m:
            heading = _clean_inline(m.group(1)).strip()
            if heading:
                if out and out[-1].strip():
                    out.append("")
                out.append(heading)
                out.append("")
            i += 1
            continue

        line = re.sub(r"^\s{0,3}(?:>\s?)+", "", line)
        m = re.match(r"^(\s*)[-*+]\s+\[[ xX]\]\s+(.*)$", line)
        if m:
            line = f"{m.group(1)}- {m.group(2)}"
        else:
            line = re.sub(r"^(\s*)[*+]\s+", r"\1- ", line)
            line = re.sub(r"^(\s*)-([ \t]+)", r"\1- ", line)

        line = _clean_inline(line)
        out.append(line.rstrip())
        i += 1

    result: list[str] = []
    blank = 0
    for ln in out:
        if ln.strip():
            blank = 0
            result.append(ln)
        else:
            blank += 1
            if blank <= 1:
                result.append("")
    while result and not result[0].strip():
        result.pop(0)
    while result and not result[-1].strip():
        result.pop()
    return "\n".join(result)
