"""任务快照/状态文件读写与通用状态判断."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from campus.solve.cache import atomic_write_json
from campus.task.contracts import TaskState, state_label

__all__ = [
    "atomic_write_json",
    "save_snapshot",
    "load_snapshot",
    "read_state",
    "write_state",
    "read_json",
    "write_json",
    "state_label",
    "is_done_state",
    "task_state_path",
    "dispatch_path",
    "load_task_state",
]


def save_snapshot(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, data)


def load_snapshot(path: Path) -> dict[str, Any] | None:
    return read_json(path)


def read_json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, data)


def read_state(path: Path) -> dict[str, Any] | None:
    return read_json(path)


def write_state(path: Path, data: dict[str, Any]) -> None:
    write_json(path, data)


def task_state_path(run_dir: Path, task_id: Any) -> Path:
    return run_dir / f"task_{task_id}.json"


def dispatch_path(run_dir: Path) -> Path:
    return run_dir / "dispatch.json"


def is_done_state(state: dict[str, Any] | None) -> bool:
    """本地状态已完成 (状态为 done 或 submitted 为 True)."""
    if not state:
        return False
    return state_label(state) == "done" or state.get("submitted") is True


def load_task_state(
    platform: str,
    task_id: Any,
    run_dir: Path,
) -> TaskState:
    raw = read_state(task_state_path(run_dir, task_id))
    return TaskState.from_raw(platform, str(task_id), raw, run_dir)
