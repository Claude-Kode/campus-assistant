#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""根据智慧树原始题目 JSON 生成统一答案计划 answer_plan.json.

流程:
    原始题目 JSON -> 归一化题目 -> 调用本地桥接 POST /answer/batch
    -> 校验通过的结果写入统一计划 -> 供 zhs_exam_batch.py 执行.

用法:
    python -m campus.execute.zhihuishu.exam_plan 原始题目.json
    python -m campus.execute.zhihuishu.exam_plan 原始题目.json --output answer_plan.json --only 1,2
    python -m campus.execute.zhihuishu.exam_plan 原始题目.json --bridge-url http://127.0.0.1:8765
"""

from __future__ import annotations

import argparse
import json
import sys
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from campus.solve.cache import atomic_write_json
from campus.solve.plain_text import markdown_to_plain
from campus.solve.normalizer import zhihuishu_kind

DEFAULT_BRIDGE_URL = "http://127.0.0.1:8765"


def build_item_from_question(index: int, payload: dict[str, Any]) -> dict[str, Any]:
    qtype = payload.get("questionType")
    kind = zhihuishu_kind(qtype)
    type_name = str(payload.get("questionTypeName") or "")
    options_raw: list[str] = []
    blank_count = None
    option_vos = payload.get("optionVos") or []
    if isinstance(option_vos, list) and option_vos:
        ordered = sorted(
            [o for o in option_vos if isinstance(o, dict)],
            key=lambda o: int(o.get("sort") or 0),
        )
        if kind in ("single", "multiple", "judge"):
            options_raw = [str(o.get("content") or "") for o in ordered]
        elif kind == "fill":
            blank_count = len(ordered)
    item: dict[str, Any] = {
        "id": index,
        "questionId": payload.get("id"),
        "stem": str(payload.get("content") or ""),
        "options": options_raw,
        "kind": kind,
        "type": type_name or kind,
        "questionTypeName": type_name,
    }
    if blank_count:
        item["blank_count"] = blank_count
    return item


def post_json(url: str, payload: dict[str, Any], timeout: int) -> dict[str, Any]:
    data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json; charset=utf-8"},
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return json.loads(resp.read().decode("utf-8"))


def main() -> int:
    parser = argparse.ArgumentParser(description="智慧树原始题目 JSON -> 统一答案计划")
    parser.add_argument("raw_json", help="原始题目 JSON 路径")
    parser.add_argument("--output", help="输出计划路径, 默认与输入同目录的 answer_plan.json")
    parser.add_argument("--bridge-url", default=DEFAULT_BRIDGE_URL)
    parser.add_argument("--only", help="只生成指定题号, 逗号分隔, 例如 1,2")
    parser.add_argument("--timeout", type=int, default=600)
    parser.add_argument("--no-cache", action="store_true", help="本次不使用答案缓存")
    args = parser.parse_args()

    raw_path = Path(args.raw_json)
    data = json.loads(raw_path.read_text(encoding="utf-8"))
    raw_questions = data.get("questions") if isinstance(data, dict) else data
    if not isinstance(raw_questions, list):
        print("错误: 原始题目 JSON 缺少 questions 数组")
        return 2
    only_set: set[int] | None = None
    if args.only:
        try:
            only_set = {int(x.strip()) for x in args.only.split(",") if x.strip()}
        except ValueError:
            print("错误: --only 必须是逗号分隔的数字")
            return 2

    items: list[dict[str, Any]] = []
    meta_by_index: dict[int, dict[str, Any]] = {}
    for pos, raw_q in enumerate(raw_questions, 1):
        if only_set is not None and pos not in only_set:
            continue
        payload = raw_q.get("payload") if isinstance(raw_q, dict) and isinstance(raw_q.get("payload"), dict) else raw_q
        if not isinstance(payload, dict):
            continue
        idx = int(raw_q.get("apiOrder") or pos) if isinstance(raw_q, dict) else pos
        if only_set is not None and idx not in only_set:
            continue
        item = build_item_from_question(idx, payload)
        items.append(item)
        meta_by_index[idx] = {
            "questionId": payload.get("id"),
            "type": payload.get("questionTypeName"),
            "questionType": payload.get("questionType"),
        }

    if not items:
        print("错误: 没有可生成的题目")
        return 2

    url = args.bridge_url.rstrip("/") + "/answer/batch"
    print(f"[请求] 向桥接发送 {len(items)} 道题: {url}", flush=True)
    try:
        response = post_json(
            url,
            {"items": items, "use_cache": not args.no_cache},
            timeout=args.timeout,
        )
    except Exception as exc:
        print(f"错误: 调用桥接失败: {exc}")
        return 1

    if not response.get("data") or not isinstance(response["data"].get("items"), list):
        print(f"错误: 桥接返回异常: {json.dumps(response, ensure_ascii=False)[:400]}")
        return 1

    results: list[dict[str, Any]] = []
    failed_count = 0
    for api_item in response["data"]["items"]:
        idx = int(api_item.get("id"))
        answer = api_item.get("answer") or {}
        valid = bool(answer.get("valid"))
        if not valid:
            failed_count += 1
        values = answer.get("values") or []
        text_values = answer.get("text_values") or []
        if not (answer.get("letters") or []):
            # 智慧树文本工作台不渲染 Markdown, 文本答案统一转为纯文本
            values = [markdown_to_plain(str(x)) for x in values]
            text_values = [markdown_to_plain(str(x)) for x in text_values]
        entry = {
            "index": idx,
            "questionId": meta_by_index.get(idx, {}).get("questionId"),
            "type": meta_by_index.get(idx, {}).get("type"),
            "kind": (answer.get("letters") and ("multiple" if len(answer.get("letters") or []) > 1 else "single")) or ("fill" if len(text_values) > 1 else "essay"),
            "letters": answer.get("letters") or [],
            "values": values,
            "text_values": text_values,
            "valid": valid,
            "errors": answer.get("errors") or [],
            "repaired": answer.get("repaired") or [],
            "cache_hit": bool(api_item.get("cache_hit")),
            "raw": answer.get("raw") or {},
        }
        # 保留桥接给出的实际 kind (优先)
        results.append(entry)

    # 用请求题目中的 kind 修正计划条目的 kind, 避免靠答案长度猜测
    kind_by_index = {item["id"]: item.get("kind") for item in items}
    for entry in results:
        entry["kind"] = kind_by_index.get(entry["index"]) or entry.get("kind")

    output_path = Path(args.output) if args.output else raw_path.with_name("answer_plan.json")
    plan = {
        "source": str(raw_path),
        "exam_url": data.get("url") if isinstance(data, dict) else None,
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "meta": response.get("meta") or {},
        "failed": response.get("data", {}).get("failed") or [],
        "results": results,
    }
    atomic_write_json(output_path, plan)

    meta = response.get("meta") or {}
    usage = meta.get("usage") or {}
    print(f"[完成] 计划已写入: {output_path}")
    print(
        f"[统计] 题目={len(results)}, 未通过校验={failed_count}, "
        f"缓存命中={meta.get('cache_hits', 0)}, AI调用={meta.get('calls', 0)}, "
        f"输入token={usage.get('input', 0)}, 输出token={usage.get('output', 0)}, "
        f"缓存读取={usage.get('cache_read', 0)}, 推理token={usage.get('reasoning', 0)}",
        flush=True,
    )
    for entry in results:
        state = "OK" if entry["valid"] else "FAIL"
        ans = entry["letters"] or entry["text_values"] or entry["values"]
        print(f"  Q{entry['index']:02d} [{state}] kind={entry['kind']} cache_hit={entry['cache_hit']} answer={str(ans)[:120]}")
    return 0 if failed_count == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main())
