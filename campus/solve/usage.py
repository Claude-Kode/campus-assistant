#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""opencode 用量解析与 token 统计.

opencode run --format json 的 step_finish 事件带有:
    part.tokens = {input, output, reasoning, cache: {read, write}}
    part.cost
本模块负责解析事件流并把每次调用的用量追加到 data/logs/token_usage.jsonl.
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any

from campus.config import DATA_DIR

LOG_DIR = DATA_DIR / "logs"
USAGE_LOG = LOG_DIR / "token_usage.jsonl"


def empty_usage() -> dict[str, int]:
    return {
        "input": 0,
        "output": 0,
        "reasoning": 0,
        "cache_read": 0,
        "cache_write": 0,
    }


def parse_opencode_events(stdout: str) -> dict[str, Any]:
    """解析 opencode --format json 的 JSONL 输出."""
    texts: list[str] = []
    errors: list[str] = []
    usage = empty_usage()
    cost = 0.0
    session_ids: list[str] = []
    events = 0

    for raw_line in (stdout or "").splitlines():
        line = raw_line.strip()
        if not line.startswith("{"):
            continue
        try:
            event = json.loads(line)
        except Exception:
            continue
        events += 1
        etype = event.get("type")
        sid = event.get("sessionID")
        if sid and sid not in session_ids:
            session_ids.append(str(sid))
        part = event.get("part") or {}
        if etype == "text":
            text = part.get("text")
            if isinstance(text, str):
                texts.append(text)
        elif etype == "error":
            err = event.get("error") or {}
            errors.append(str(err.get("message") or err))
        elif etype == "step_finish":
            tokens = part.get("tokens") or {}
            if isinstance(tokens, dict):
                usage["input"] += int(tokens.get("input") or 0)
                usage["output"] += int(tokens.get("output") or 0)
                usage["reasoning"] += int(tokens.get("reasoning") or 0)
                cache = tokens.get("cache") or {}
                if isinstance(cache, dict):
                    usage["cache_read"] += int(cache.get("read") or 0)
                    usage["cache_write"] += int(cache.get("write") or 0)
            try:
                cost += float(part.get("cost") or 0)
            except (TypeError, ValueError):
                pass

    return {
        "text": "\n".join(texts).strip(),
        "errors": errors,
        "usage": usage,
        "cost": round(cost, 8),
        "sessions": session_ids,
        "events": events,
    }


def total_input_tokens(usage: dict[str, Any]) -> int:
    """输入总量包含普通输入和缓存读取, 便于观察总上下文规模."""
    return (
        int(usage.get("input") or 0)
        + int(usage.get("cache_read") or 0)
        + int(usage.get("cache_write") or 0)
    )


def append_usage_record(record: dict[str, Any], log_path: Path | None = None) -> None:
    """追加一条用量记录到 JSONL 日志."""
    path = log_path or USAGE_LOG
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = dict(record)
    payload.setdefault("time", datetime.now().isoformat(timespec="seconds"))
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(payload, ensure_ascii=False) + "\n")


def read_usage_records(log_path: Path | None = None) -> list[dict[str, Any]]:
    path = log_path or USAGE_LOG
    if not path.exists():
        return []
    records: list[dict[str, Any]] = []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            item = json.loads(line)
        except Exception:
            continue
        if isinstance(item, dict):
            records.append(item)
    return records


def summarize_usage(log_path: Path | None = None, date: str | None = None) -> dict[str, Any]:
    """汇总 token 用量, 区分真实 AI 调用与缓存命中. date 为 YYYY-MM-DD 时只统计当天."""
    records = read_usage_records(log_path)
    if date:
        records = [item for item in records if str(item.get("time") or "").startswith(date)]
    total = {
        "input": 0,
        "output": 0,
        "reasoning": 0,
        "cache_read": 0,
        "cache_write": 0,
    }
    cost = 0.0
    api_calls = 0
    cache_hits = 0
    errors = 0
    retries = 0
    durations = 0.0
    for item in records:
        if item.get("cache_hit"):
            cache_hits += 1
            continue
        usage = item.get("usage") or {}
        for key in total:
            total[key] += int(usage.get(key) or 0)
        try:
            cost += float(item.get("cost") or 0)
        except (TypeError, ValueError):
            pass
        api_calls += 1
        if item.get("error"):
            errors += 1
        if item.get("retry"):
            retries += 1
        try:
            durations += float(item.get("duration_ms") or 0)
        except (TypeError, ValueError):
            pass
    total["total_input"] = (
        total["input"] + total["cache_read"] + total["cache_write"]
    )
    total["total_tokens"] = total["total_input"] + total["output"] + total["reasoning"]
    return {
        "records": len(records),
        "api_calls": api_calls,
        "cache_hits": cache_hits,
        "errors": errors,
        "retries": retries,
        "total": total,
        "cost": round(cost, 8),
        "avg_duration_ms": round(durations / api_calls, 1) if api_calls else 0,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="opencode token 用量统计")
    sub = parser.add_subparsers(dest="command", required=True)
    p_sum = sub.add_parser("summary", help="输出用量汇总")
    p_sum.add_argument("--log", default=str(USAGE_LOG))
    p_sum.add_argument("--date", default="", help="只统计指定日期, 格式 YYYY-MM-DD")
    p_clear = sub.add_parser("clear", help="清空用量日志 (仅清理统计, 不删答案缓存)")
    p_clear.add_argument("--log", default=str(USAGE_LOG))
    args = parser.parse_args()

    if args.command == "summary":
        print(json.dumps(summarize_usage(Path(args.log), date=args.date or None), ensure_ascii=False, indent=2))
        return 0
    if args.command == "clear":
        path = Path(args.log)
        if path.exists():
            path.unlink()
        print(f"已清空: {path}")
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
