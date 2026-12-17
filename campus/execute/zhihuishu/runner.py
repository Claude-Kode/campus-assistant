#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""智慧树平台兼容入口.

通用流程已迁移到 campus.task.runner; 这里保留旧入口和旧辅助符号,
保证 `campus zhs-auto ...` 与 `python -m campus.execute.zhihuishu.runner ...`
的命令, 选项与输出不变.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

from campus.access.session import platform_state_path
from campus.config import DATA_DIR
from campus.task import scheduler
from campus.task.contracts import now_iso
from campus.task.registry import get_adapter
from campus.task.runner import build_parser as _build_task_parser
from campus.task.runner import (
    cmd_courses,
    cmd_dispatch,
    cmd_run,
    cmd_status,
    cmd_tasks,
    main as _task_main,
)
from campus.task.store import (
    load_snapshot,
    read_state,
    save_snapshot,
    state_label,
)

COURSES_ROOT = DATA_DIR / "courses"
STATE = platform_state_path("zhihuishu")
DESCRIPTION = "智慧树平台统一入口 (课程发现, 任务爬取, 批量执行)"
COMMAND_NAME = "campus zhs-auto"

_now_iso = now_iso
_read_state = read_state
_state_label = state_label
_dispatch_loop = scheduler.dispatch_loop
_spawn_dispatcher = scheduler.spawn_dispatcher


def course_dir(course: dict[str, Any]) -> Path:
    key = f"{course.get('course_id')}_{course.get('class_id')}"
    return COURSES_ROOT / key


def build_parser():
    adapter = get_adapter("zhihuishu")
    parser = _build_task_parser(adapter, include_platform=False, include_verify=False, description=DESCRIPTION)
    parser.set_defaults(adapter=adapter, command_name=COMMAND_NAME)
    return parser


def main() -> int:
    return _task_main(
        adapter=get_adapter("zhihuishu"),
        include_platform=False,
        include_verify=False,
        description=DESCRIPTION,
        command_name=COMMAND_NAME,
    )


if __name__ == "__main__":
    raise SystemExit(main())
