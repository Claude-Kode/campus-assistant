#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""本地 AI 答题桥接服务 (基于 opencode CLI).

作用:
    自动答题脚本通过 HTTP 把题目发到本服务, 本服务调用 `opencode run` 让 AI 作答,
    并把答案转换成原题库接口的返回格式. 内置:
        - 题目 HTML 归一化
        - 内容哈希答案缓存
        - 图片本地缓存与可选 OCR
        - 批量请求, 只用一次 opencode 调用处理多题
        - 本地答案校验和定点修复重问
        - token 用量统计

用法:
    python opencode_ai_bridge.py
    # 可选环境变量:
    #   OPENCODE_BRIDGE_HOST  默认 127.0.0.1
    #   OPENCODE_BRIDGE_PORT  默认 8765
    #   OPENCODE_MODEL        默认 deepseek/deepseek-flash
    #   OPENCODE_AGENT        默认 exam-answer, 设为空字符串则不传 --agent
    #   OPENCODE_CMD          默认从 PATH 查找 opencode
    #   OPENCODE_TIMEOUT_SEC  默认 180
    #   OPENCODE_BATCH_SIZE   默认 8
    #   OPENCODE_MAX_RETRIES  默认 1
    #   OPENCODE_EXPLANATION  默认 0, 设为 1 时才要求并返回 explanation
    #   OPENCODE_ISOLATED_CONFIG 默认 1, 为答题启动独立的极简配置, 屏蔽全局 AGENTS.md/instructions/skills

接口:
    GET  /health       -> {"ok": true, "model": "...", ...}
    GET  /stats        -> token 用量汇总和缓存统计
    POST /answer       -> 单题请求, 请求体:
        {
          "stem": "题干, 图片可用 <img src=\"...\"> 表示",
          "options": ["选项A内容", "..."],
          "type": "0",          // 兼容旧题型编号, 0 单选 / 1 多选 / 2 填空 / 3 判断 / 4 简答
          "kind": "single",     // 推荐, 平台无关题型: single/multiple/judge/fill/essay
          "blank_count": 2,     // 可选, 填空题空数
          "images": ["..."]     // 可选, 额外图片 URL 或 {"url": "..."}
        }
      返回体保持原格式:
        {
          "success": true,
          "data": {"items": [{"stem": "...", "answer": {"kind": "text", "values": ["..."], ...}}]},
          "error": null,
          "meta": {"model": "...", "cache_hit": false, "usage": {...}}
        }
    POST /answer/batch -> 批量请求, 请求体:
        {
          "items": [
            {"id": 1, "stem": "...", "options": ["..."], "kind": "single"},
            {"id": 2, "stem": "...", "options": [], "kind": "essay"}
          ],
          "include_explanation": false,
          "use_cache": true
        }
      返回体:
        {
          "success": true,
          "data": {"items": [{"id": 1, "answer": {"values": [...], ...}}, ...], "failed": []},
          "error": null,
          "meta": {"model": "...", "cache_hits": 0, "calls": 1, "usage": {...}}
        }
"""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

from campus.config import DATA_DIR, ROOT
from campus.solve.cache import (
    ANSWER_CACHE_DIR,
    IMAGE_CACHE_DIR,
    cache_dir_stats,
    fetch_image_to_cache,
    get_cached_answer,
    set_cached_answer,
    build_cache_key,
)
from campus.solve.validator import is_valid, parse_and_validate  # noqa: E402
from campus.solve.plain_text import markdown_to_plain  # noqa: E402
from campus.solve.normalizer import normalize_question  # noqa: E402
from campus.solve.usage import (  # noqa: E402
    append_usage_record,
    empty_usage,
    parse_opencode_events,
    summarize_usage,
)

try:
    from campus.solve.ocr import get_cached_ocr_text  # noqa: E402
except Exception:  # pragma: no cover - OCR 是可选项
    def get_cached_ocr_text(sha256: str, path: str | None) -> str | None:
        return None

HOST = os.environ.get("OPENCODE_BRIDGE_HOST", "127.0.0.1")
PORT = int(os.environ.get("OPENCODE_BRIDGE_PORT", "8765"))
MODEL = os.environ.get("OPENCODE_MODEL", "deepseek/deepseek-flash")
TIMEOUT = int(os.environ.get("OPENCODE_TIMEOUT_SEC", "180"))
OPENCODE_CMD = os.environ.get("OPENCODE_CMD") or shutil.which("opencode") or "opencode"
AGENT = os.environ.get("OPENCODE_AGENT", "exam-answer").strip()
BATCH_SIZE = max(1, int(os.environ.get("OPENCODE_BATCH_SIZE", "8")))
MAX_RETRIES = max(0, int(os.environ.get("OPENCODE_MAX_RETRIES", "1")))
INCLUDE_EXPLANATION_DEFAULT = os.environ.get("OPENCODE_EXPLANATION", "0") == "1"
PROMPT_VERSION = "20261216-v2"
ISOLATED_CONFIG = os.environ.get("OPENCODE_ISOLATED_CONFIG", "1") == "1"
ANSWER_CONFIG_DIR = DATA_DIR / "opencode_min"
_ISOLATED_ENV: dict[str, str] | None = None
_ISOLATED_LOCK = threading.Lock()


def _global_opencode_config_path() -> Path | None:
    override = os.environ.get("OPENCODE_GLOBAL_CONFIG", "").strip()
    if override and Path(override).exists():
        return Path(override)
    base = Path.home() / ".config" / "opencode"
    for name in ("opencode.json", "opencode.jsonc"):
        candidate = base / name
        if candidate.exists():
            return candidate
    return None


def get_isolated_env() -> dict[str, str]:
    """为答题生成独立极简 opencode 配置, 避免加载全局 AGENTS.md, instructions 和 skills.

    只保留当前模型所属 provider 的配置, 把 apiKey 改为环境变量占位符, 实际值在子进程环境中传入.
    返回需要注入子进程的环境变量; 初始化失败或关闭开关时返回空字典.
    """
    global _ISOLATED_ENV
    if not ISOLATED_CONFIG:
        return {}
    if _ISOLATED_ENV is not None:
        return _ISOLATED_ENV
    with _ISOLATED_LOCK:
        if _ISOLATED_ENV is not None:
            return _ISOLATED_ENV
        env: dict[str, str] = {}
        try:
            global_path = _global_opencode_config_path()
            if global_path is None:
                raise RuntimeError("找不到全局 opencode 配置")
            raw = json.loads(global_path.read_text(encoding="utf-8"))
            provider_id = MODEL.split("/", 1)[0] if "/" in MODEL else "deepseek"
            providers = raw.get("providers") or raw.get("provider") or {}
            provider = providers.get(provider_id) if isinstance(providers, dict) else None
            if not isinstance(provider, dict):
                raise RuntimeError(f"全局配置中缺少 provider {provider_id}")
            provider = copy.deepcopy(provider)
            api_key = ""

            def scrub(obj: Any) -> None:
                nonlocal api_key
                if isinstance(obj, dict):
                    for key, value in list(obj.items()):
                        if key in ("apiKey", "api_key") and isinstance(value, str) and value:
                            api_key = value
                            obj[key] = "{env:OPENCODE_ANSWER_API_KEY}"
                        else:
                            scrub(value)
                elif isinstance(obj, list):
                    for item in obj:
                        scrub(item)

            scrub(provider)
            minimal = {
                "$schema": "https://opencode.ai/config.json",
                "model": MODEL,
                "update": "disable",
                "instructions": [],
                "skills": [],
                "providers": {provider_id: provider},
            }
            ANSWER_CONFIG_DIR.mkdir(parents=True, exist_ok=True)
            config_file = ANSWER_CONFIG_DIR / "opencode.json"
            config_file.write_text(json.dumps(minimal, ensure_ascii=False, indent=2), encoding="utf-8")
            empty_dir = ANSWER_CONFIG_DIR / "empty_config_dir"
            empty_dir.mkdir(parents=True, exist_ok=True)
            env = {
                "OPENCODE_CONFIG": str(config_file),
                "OPENCODE_CONFIG_DIR": str(empty_dir),
                "OPENCODE_DISABLE_AUTOUPDATE": "1",
                "OPENCODE_DISABLE_MODELS_FETCH": "1",
                "OPENCODE_DISABLE_EXTERNAL_SKILLS": "1",
                "OPENCODE_DISABLE_CLAUDE_CODE_PROMPT": "1",
                "OPENCODE_DISABLE_CLAUDE_CODE_SKILLS": "1",
            }
            if api_key:
                env["OPENCODE_ANSWER_API_KEY"] = api_key
        except Exception as exc:
            print(f"[bridge] 隔离配置初始化失败, 回退共享配置: {exc}", flush=True)
            env = {}
        _ISOLATED_ENV = env
        return _ISOLATED_ENV


def api_error(message: str) -> dict[str, Any]:
    return {
        "success": False,
        "data": None,
        "error": {"code": "AI_BRIDGE_ERROR", "message": message, "details": None},
        "meta": None,
    }


def extract_json_object(text: str) -> dict[str, Any] | None:
    cleaned = (text or "").strip()
    cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
    cleaned = re.sub(r"\s*```$", "", cleaned)
    candidates: list[str] = [cleaned]
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        candidates.append(cleaned[start:end + 1])
    # 也尝试从 ```json 代码块中提取
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", cleaned, re.DOTALL | re.IGNORECASE)
    if m:
        candidates.append(m.group(1))
    for candidate in candidates:
        try:
            obj = json.loads(candidate)
            if isinstance(obj, dict):
                return obj
        except Exception:
            continue
    return None


def _aggregate_usage(total: dict[str, Any], usage: dict[str, Any], cost: float = 0.0) -> None:
    for key in ("input", "output", "reasoning", "cache_read", "cache_write"):
        total[key] = int(total.get(key) or 0) + int(usage.get(key) or 0)
    total["cost"] = round(float(total.get("cost") or 0) + float(cost or 0), 8)


def prepare_bundle(payload: dict[str, Any], fallback_id: Any) -> dict[str, Any]:
    """归一化题目, 缓存图片并计算答案缓存 key."""
    normalized = normalize_question(payload)
    image_infos: list[dict[str, Any]] = []
    for url in normalized["images"]:
        info = fetch_image_to_cache(url)
        if info.get("ok") and info.get("path"):
            info["ocr_text"] = get_cached_ocr_text(info["sha256"], info["path"])
        else:
            info["ocr_text"] = None
        image_infos.append(info)
    image_hashes = [str(info.get("sha256") or "") for info in image_infos]
    cache_key = build_cache_key(normalized, image_hashes, MODEL, PROMPT_VERSION)
    bundle = {
        "id": payload.get("id", fallback_id),
        "payload": payload,
        "normalized": normalized,
        "image_infos": image_infos,
        "image_hashes": image_hashes,
        "cache_key": cache_key,
        "raw_stem": normalized.get("raw_stem") or "",
    }
    return bundle


def _render_question(
    bundle: dict[str, Any],
    attachment_map: dict[str, str],
    attachments: list[str],
) -> str:
    """把题目渲染为紧凑 prompt 行, 同时收集需要附件的图片."""
    normalized = bundle["normalized"]
    image_infos = bundle["image_infos"]

    def repl_marker(match: re.Match[str]) -> str:
        try:
            idx = int(match.group(1))
        except ValueError:
            return match.group(0)
        if idx < 1 or idx > len(image_infos):
            return match.group(0)
        info = image_infos[idx - 1]
        ocr_text = info.get("ocr_text")
        if ocr_text:
            compact = re.sub(r"\s+", " ", str(ocr_text)).strip()
            return f"[图{idx}: {compact}]"
        if not info.get("ok") or not info.get("path"):
            return f"[图{idx}: 图片获取失败]"
        sha = str(info.get("sha256") or info.get("path"))
        if sha not in attachment_map:
            ext = Path(str(info["path"])).suffix or ".png"
            filename = f"img_{len(attachment_map) + 1:02d}{ext}"
            attachment_map[sha] = filename
            attachments.append(str(info["path"]))
        return f"[图{idx} -> {attachment_map[sha]}]"

    stem = re.sub(r"\[图(\d+)\]", repl_marker, normalized.get("stem_text") or "")
    lines = [
        f"题型: {normalized.get('type_name') or '未知题型'}",
        f"题干: {stem}",
    ]
    options = normalized.get("options_text") or []
    if options:
        rendered = [re.sub(r"\[图(\d+)\]", repl_marker, str(opt)) for opt in options]
        lines.append("选项:")
        for idx, opt in enumerate(rendered):
            lines.append(f"{chr(65 + idx)}. {opt}")
    if normalized.get("kind") == "fill" and normalized.get("blank_count"):
        lines.append(f"空数: {normalized['blank_count']}")
    return "\n".join(lines)


def build_prompt(
    bundles: list[dict[str, Any]],
    include_explanation: bool = False,
    previous: dict[str, dict[str, Any]] | None = None,
) -> tuple[str, list[str]]:
    """构造单题或批量 prompt. 返回 (prompt, 需要附件的图片路径列表)."""
    attachment_map: dict[str, str] = {}
    attachments: list[str] = []
    lines: list[str] = []

    if len(bundles) == 1:
        bundle = bundles[0]
        lines.append("只输出一个 JSON 对象, 不要 Markdown 代码块或额外文字.")
        lines.append("问答题用纯文本, 不要 Markdown 标记; 表格写成 '列名: 值; 列名: 值'.")
        if include_explanation:
            lines.append('输出格式: {"answers":["..."],"explanation":"简要理由"}')
        else:
            lines.append('输出格式: {"answers":["..."]} (选择题放字母, 问答题只放一段完整文本)')
        prev = (previous or {}).get(str(bundle["id"]))
        if prev:
            lines.append(f"上次答案未通过校验, 错误: {'; '.join(prev.get('errors') or [])[:300]}")
            lines.append(f"上次输出: {json.dumps(prev.get('raw'), ensure_ascii=False)[:500]}")
        lines.append("")
        lines.append(_render_question(bundle, attachment_map, attachments))
        prompt = "\n".join(lines)
        return prompt, attachments

    lines.append(
        '批量答题, 只输出 JSON 对象: {"items":[{"id":题号,"answers":["..."]}, ...]}, 不要代码块或额外文字.'
    )
    if include_explanation:
        lines.append("每项可附带 explanation 字段.")
    lines.append("答案放 answers: 选择题放字母, 问答题只放一段完整文本.")
    lines.append("问答题用纯文本, 不要 Markdown 标记; 表格写成 '列名: 值; 列名: 值'.")
    for bundle in bundles:
        lines.append("")
        lines.append(f"=== 题目 id={bundle['id']} ===")
        prev = (previous or {}).get(str(bundle["id"]))
        if prev:
            lines.append(f"上次错误: {'; '.join(prev.get('errors') or [])[:300]}")
            lines.append(f"上次输出: {json.dumps(prev.get('raw'), ensure_ascii=False)[:400]}")
        lines.append(_render_question(bundle, attachment_map, attachments))
    return "\n".join(lines), attachments


def call_opencode(prompt: str, image_paths: list[str]) -> dict[str, Any]:
    """调用 opencode run 并解析 JSONL 事件, 返回文本, 错误和 token 用量."""
    isolated_env = get_isolated_env()
    args = [OPENCODE_CMD, "run"]
    if isolated_env:
        # 独立配置需要私有 server 才会生效, 避免共享后台服务加载全局指令
        args.append("--standalone")
    args.extend(["--format", "json", "--model", MODEL])
    if AGENT:
        args.extend(["--agent", AGENT])
    for path in image_paths:
        args.extend(["-f", path])
    env = dict(os.environ)
    env["NO_COLOR"] = "1"
    env.setdefault("PYTHONIOENCODING", "utf-8")
    if isolated_env:
        env.update(isolated_env)
    proc = subprocess.run(
        args,
        input=prompt,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=TIMEOUT,
        env=env,
        cwd=str(ROOT),
    )
    parsed = parse_opencode_events(proc.stdout or "")
    stderr_text = (proc.stderr or "").strip()
    if stderr_text:
        parsed["errors"].append(stderr_text)
    parsed["returncode"] = proc.returncode
    return parsed


def parse_model_items(
    text: str,
    bundles: list[dict[str, Any]],
) -> tuple[dict[str, dict[str, Any]], str | None]:
    """解析模型输出为 id -> 原始答案解析对象."""
    obj = extract_json_object(text)
    if obj is None:
        return {}, "AI 输出不是合法 JSON"
    if len(bundles) == 1:
        # 如果模型仍返回批量结构, 尝试取对应 id
        if isinstance(obj.get("items"), list) and "answers" not in obj:
            target_id = str(bundles[0]["id"])
            for item in obj["items"]:
                if isinstance(item, dict) and str(item.get("id")) == target_id:
                    return {target_id: item}, None
            if len(obj["items"]) == 1 and isinstance(obj["items"][0], dict):
                return {str(bundles[0]["id"]): obj["items"][0]}, None
        return {str(bundles[0]["id"]): obj}, None

    items = obj.get("items")
    if not isinstance(items, list):
        return {}, "批量输出缺少 items 数组"
    result: dict[str, dict[str, Any]] = {}
    for item in items:
        if not isinstance(item, dict):
            continue
        item_id = item.get("id")
        if item_id is not None:
            result[str(item_id)] = item
    return result, None


def _cached_entry(bundle: dict[str, Any], record: dict[str, Any]) -> dict[str, Any]:
    result = record.get("result") or {}
    return {
        "valid": True,
        "result": result,
        "raw": record.get("raw_obj") or result.get("raw") or {},
        "explanation": record.get("explanation"),
        "cache_hit": True,
    }


def _cache_record(bundle: dict[str, Any], result: dict[str, Any], raw: dict[str, Any], explanation: Any) -> dict[str, Any]:
    normalized = bundle["normalized"]
    return {
        "model": MODEL,
        "prompt_version": PROMPT_VERSION,
        "kind": normalized.get("kind"),
        "type_name": normalized.get("type_name"),
        "stem_text": normalized.get("stem_text"),
        "options_text": normalized.get("options_text"),
        "image_hashes": bundle.get("image_hashes"),
        "result": {
            "kind": result.get("kind"),
            "type_name": result.get("type_name"),
            "letters": result.get("letters") or [],
            "text_values": result.get("text_values") or [],
            "values": result.get("values") or [],
            "repaired": result.get("repaired") or [],
            "errors": [],
        },
        "raw_obj": raw,
        "explanation": explanation,
    }


def _solve_chunk(
    bundles: list[dict[str, Any]],
    include_explanation: bool,
    usage_total: dict[str, Any],
    meta: dict[str, Any],
) -> dict[str, dict[str, Any]]:
    """调用一次或多次 AI 完成一组缓存未命中的题目, 返回 id -> entry."""
    entries: dict[str, dict[str, Any]] = {}
    pending = list(bundles)
    previous: dict[str, dict[str, Any]] | None = None

    for attempt in range(MAX_RETRIES + 1):
        if not pending:
            break
        prompt, attachments = build_prompt(
            pending,
            include_explanation=include_explanation,
            previous=previous if attempt > 0 else None,
        )
        t0 = time.time()
        error_text: str | None = None
        try:
            parsed = call_opencode(prompt, attachments)
        except subprocess.TimeoutExpired:
            parsed = {"text": "", "errors": [f"opencode 调用超时 ({TIMEOUT}s)"], "usage": empty_usage(), "cost": 0.0}
        except Exception as exc:
            parsed = {"text": "", "errors": [f"opencode 调用失败: {exc}"], "usage": empty_usage(), "cost": 0.0}
        duration_ms = (time.time() - t0) * 1000
        usage = parsed.get("usage") or empty_usage()
        cost = float(parsed.get("cost") or 0)
        _aggregate_usage(usage_total, usage, cost)
        meta["calls"] = int(meta.get("calls") or 0) + 1
        call_errors = list(parsed.get("errors") or [])
        text = str(parsed.get("text") or "")
        if call_errors and not text:
            error_text = "; ".join(call_errors)[:300]
        append_usage_record(
            {
                "question_ids": [b["id"] for b in pending],
                "model": MODEL,
                "agent": AGENT,
                "prompt_version": PROMPT_VERSION,
                "call_type": "batch" if len(pending) > 1 else "single",
                "retry": attempt > 0,
                "batch_size": len(pending),
                "image_count": len(attachments),
                "usage": usage,
                "cost": cost,
                "duration_ms": round(duration_ms, 1),
                "error": error_text,
            }
        )

        obj_map, parse_error = parse_model_items(text, pending)
        failed: list[dict[str, Any]] = []
        for bundle in pending:
            key = str(bundle["id"])
            obj = obj_map.get(key)
            if obj is None:
                message = parse_error or f"AI 未返回题目 id={bundle['id']} 的答案"
                result = {
                    "kind": bundle["normalized"].get("kind"),
                    "type_name": bundle["normalized"].get("type_name"),
                    "letters": [],
                    "text_values": [],
                    "values": [],
                    "errors": [message],
                    "repaired": [],
                    "raw": {},
                }
                raw = {}
            else:
                result = parse_and_validate(obj, bundle["normalized"])
                raw = obj
            explanation = raw.get("explanation") if isinstance(raw, dict) else None
            entries[key] = {
                "valid": is_valid(result),
                "result": result,
                "raw": raw,
                "explanation": explanation,
                "cache_hit": False,
            }
            if not is_valid(result):
                failed.append(
                    {
                        "bundle": bundle,
                        "raw": raw,
                        "errors": result.get("errors") or ["校验失败"],
                    }
                )
            else:
                set_cached_answer(
                    bundle["cache_key"],
                    _cache_record(bundle, result, raw, explanation),
                )

        if not failed:
            break
        pending = [item["bundle"] for item in failed]
        previous = {str(item["bundle"]["id"]): {"raw": item["raw"], "errors": item["errors"]} for item in failed}
        if attempt == MAX_RETRIES:
            for item in failed:
                entries[str(item["bundle"]["id"])]["valid"] = False
    return entries


def _api_item(bundle: dict[str, Any], entry: dict[str, Any]) -> dict[str, Any]:
    result = entry.get("result") or {}
    raw = entry.get("raw") or {}
    values = result.get("values") or []
    text_values = result.get("text_values") or []
    letters = result.get("letters") or []
    if not letters and result.get("kind") not in {"single", "multiple", "judge"}:
        # 智慧树文本工作台不渲染 Markdown, 文本答案统一转为纯文本
        values = [markdown_to_plain(str(v)) for v in values]
        text_values = [markdown_to_plain(str(v)) for v in text_values]
    return {
        "id": bundle["id"],
        "stem": bundle["raw_stem"],
        "answer": {
            "kind": "text",
            "values": values,
            "letters": letters,
            "text_values": text_values,
            "raw": raw,
            "repaired": result.get("repaired") or [],
            "errors": result.get("errors") or [],
            "valid": bool(entry.get("valid")),
        },
        "cache_hit": bool(entry.get("cache_hit")),
    }


def process_payloads(
    payloads: list[dict[str, Any]],
    include_explanation: bool | None = None,
    use_cache: bool = True,
) -> dict[str, Any]:
    """处理单题或批量题目请求, 返回统一结果结构和调用 meta."""
    if include_explanation is None:
        include_explanation = INCLUDE_EXPLANATION_DEFAULT
    usage_total = dict(empty_usage())
    usage_total["cost"] = 0.0
    meta: dict[str, Any] = {
        "model": MODEL,
        "agent": AGENT,
        "prompt_version": PROMPT_VERSION,
        "cache_hits": 0,
        "calls": 0,
        "usage": usage_total,
    }
    bundles: list[dict[str, Any]] = []
    entries: dict[str, dict[str, Any]] = {}
    uncached: list[dict[str, Any]] = []

    for idx, payload in enumerate(payloads):
        bundle = prepare_bundle(payload, fallback_id=idx)
        bundles.append(bundle)
        key = str(bundle["id"])
        cached = get_cached_answer(bundle["cache_key"]) if use_cache else None
        if cached:
            entries[key] = _cached_entry(bundle, cached)
            meta["cache_hits"] = int(meta["cache_hits"]) + 1
            append_usage_record(
                {
                    "question_ids": [bundle["id"]],
                    "model": MODEL,
                    "agent": AGENT,
                    "prompt_version": PROMPT_VERSION,
                    "call_type": "cache",
                    "cache_hit": True,
                    "retry": False,
                    "batch_size": 0,
                    "image_count": 0,
                    "usage": empty_usage(),
                    "cost": 0,
                    "duration_ms": 0,
                    "error": None,
                }
            )
        else:
            uncached.append(bundle)

    # 按批次调用 AI, 控制单次请求规模
    for start in range(0, len(uncached), BATCH_SIZE):
        chunk = uncached[start:start + BATCH_SIZE]
        chunk_entries = _solve_chunk(chunk, include_explanation, usage_total, meta)
        entries.update(chunk_entries)

    api_items: list[dict[str, Any]] = []
    failed: list[dict[str, Any]] = []
    for bundle in bundles:
        entry = entries.get(str(bundle["id"])) or {
            "valid": False,
            "result": {"errors": ["内部错误: 无结果"]},
            "raw": {},
            "cache_hit": False,
        }
        item = _api_item(bundle, entry)
        api_items.append(item)
        if not entry.get("valid"):
            failed.append({"id": bundle["id"], "errors": item["answer"]["errors"]})

    meta["usage"] = usage_total
    return {"items": api_items, "failed": failed, "meta": meta}


def answer_question(payload: dict[str, Any]) -> dict[str, Any]:
    """单题接口兼容实现."""
    result = process_payloads([payload])
    item = result["items"][0]
    answer = item["answer"]
    if item["answer"]["valid"] is False:
        message = "; ".join(answer.get("errors") or ["AI 未给出有效答案"])
        return api_error(message)
    return {
        "success": True,
        "data": {
            "items": [
                {
                    "stem": item["stem"],
                    "answer": {
                        "kind": "text",
                        "values": answer["values"],
                        "letters": answer["letters"],
                        "text_values": answer["text_values"],
                        "raw": answer["raw"],
                        "repaired": answer["repaired"],
                    },
                }
            ]
        },
        "error": None,
        "meta": {
            "credit_remaining": None,
            "model": MODEL,
            "agent": AGENT,
            "prompt_version": PROMPT_VERSION,
            "explanation": None,
            "cache_hit": item["cache_hit"],
            "usage": result["meta"]["usage"],
        },
    }


def answer_batch(payload: dict[str, Any]) -> dict[str, Any]:
    """批量接口实现."""
    raw_items = payload.get("items") if isinstance(payload, dict) else None
    if not isinstance(raw_items, list) or not raw_items:
        return api_error("items 必须是非空数组")
    items: list[dict[str, Any]] = []
    for idx, item in enumerate(raw_items):
        if not isinstance(item, dict):
            return api_error(f"items[{idx}] 必须是 JSON 对象")
        if "id" not in item:
            item = dict(item)
            item["id"] = idx + 1
        items.append(item)
    include_explanation = bool(payload.get("include_explanation", INCLUDE_EXPLANATION_DEFAULT))
    use_cache = bool(payload.get("use_cache", True))
    result = process_payloads(items, include_explanation=include_explanation, use_cache=use_cache)
    all_ok = len(result["failed"]) == 0
    return {
        "success": all_ok,
        "data": {"items": result["items"], "failed": result["failed"]},
        "error": None if all_ok else {
            "code": "AI_BRIDGE_PARTIAL",
            "message": f"{len(result['failed'])} 道题未通过校验",
            "details": result["failed"],
        },
        "meta": result["meta"],
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "OpenCodeAIBridge/2.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        print(f"[bridge] {self.address_string()} {fmt % args}", flush=True)

    def _send_json(self, status: int, body: dict[str, Any]) -> None:
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()
        self.wfile.write(data)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "POST, GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        if path in ("/health", "/"):
            self._send_json(
                200,
                {
                    "ok": True,
                    "model": MODEL,
                    "agent": AGENT,
                    "prompt_version": PROMPT_VERSION,
                    "command": OPENCODE_CMD,
                    "isolated_config": bool(get_isolated_env()),
                    "config_dir": str(ANSWER_CONFIG_DIR),
                },
            )
            return
        if path == "/stats":
            self._send_json(
                200,
                {
                    "ok": True,
                    "usage": summarize_usage(),
                    "answer_cache": cache_dir_stats(ANSWER_CACHE_DIR),
                    "image_cache": cache_dir_stats(IMAGE_CACHE_DIR),
                },
            )
            return
        self._send_json(404, api_error("not found"))

    def do_POST(self) -> None:  # noqa: N802
        path = self.path.split("?")[0]
        if path not in ("/answer", "/answer/batch"):
            self._send_json(404, api_error("not found"))
            return
        try:
            length = int(self.headers.get("Content-Length") or "0")
            raw = self.rfile.read(length) if length > 0 else b""
            payload = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("请求体必须是 JSON 对象")
        except Exception as exc:
            self._send_json(400, api_error(f"请求体解析失败: {exc}"))
            return
        try:
            if path == "/answer/batch":
                result = answer_batch(payload)
            else:
                result = answer_question(payload)
        except Exception as exc:
            result = api_error(f"桥接服务内部错误: {exc}")
        self._send_json(200, result)


def main() -> None:
    print(f"[bridge] opencode={OPENCODE_CMD}", flush=True)
    print(f"[bridge] model={MODEL}, agent={AGENT or 'default'}, prompt_version={PROMPT_VERSION}", flush=True)
    print(f"[bridge] isolated_config={bool(get_isolated_env())}, config_dir={ANSWER_CONFIG_DIR}", flush=True)
    print(f"[bridge] 监听 http://{HOST}:{PORT}", flush=True)
    print(f"[bridge] 健康检查: http://{HOST}:{PORT}/health", flush=True)
    server = ThreadingHTTPServer((HOST, PORT), Handler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n[bridge] 已停止", flush=True)
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
