"""平台无关的任务筛选逻辑."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from campus.task.contracts import TaskError, TaskRef, TaskSnapshot


def parse_only(only: str) -> set[int]:
    result: set[int] = set()
    for token in re.split(r"[,，\s]+", str(only or "")):
        token = token.strip()
        if not token:
            continue
        if not token.isdigit():
            raise TaskError(f"--only 只支持任务序号, 例如 2,3: {token}")
        result.add(int(token))
    return result


def parse_selector(selector: str) -> list[str]:
    return [token.strip() for token in re.split(r"[,，\s]+", str(selector or "")) if token.strip()]


def select_course_snapshots(
    entries: list[tuple[Path, dict[str, Any], dict[str, Any]]],
    selector: str,
) -> list[tuple[Path, dict[str, Any], dict[str, Any]]]:
    """按课程快照里的课程序号/名称/course_id/class_id 过滤 (语义与旧 _filter_course_snapshots 一致)."""
    if not selector:
        return entries
    tokens = parse_selector(selector)
    picked: list[tuple[Path, dict[str, Any], dict[str, Any]]] = []
    for entry in entries:
        _, course, _ = entry
        index = str(course.get("index") or "")
        name = str(course.get("name") or "")
        cid = str(course.get("course_id") or "")
        clsid = str(course.get("class_id") or "")
        matched = False
        for tok in tokens:
            if tok.isdigit():
                matched = tok == index or tok == cid or tok == clsid
            else:
                matched = tok in name or tok in cid or tok in clsid
            if matched:
                break
        if matched:
            picked.append(entry)
    return picked


def candidate_tasks(
    snapshot: TaskSnapshot,
    *,
    only: set[int] | None = None,
    kind: str = "",
    runnable_kinds: tuple[str, ...] = (),
) -> list[TaskRef]:
    """初筛: 任务序号 / 类型 / 可执行标志 / 平台可执行类型 (不含课程归属校验与 limit)."""
    only = only or set()
    result: list[TaskRef] = []
    for task in snapshot.tasks:
        if only and int(task.index or 0) not in only:
            continue
        if kind and task.kind != kind:
            continue
        if not task.actionable:
            continue
        if runnable_kinds and task.kind not in runnable_kinds:
            continue
        result.append(task)
    return result
