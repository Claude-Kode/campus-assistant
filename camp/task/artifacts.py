"""实验类任务的过程产物保存逻辑.

任务要求提交代码或项目工程时, 把项目本体保留到:
    <作业根目录>/<科目>/<作业名>/
作业文件夹内直接放项目本体, 最终提交物可放 artifacts/ 子目录, 并写入
.camp-task.json 记录来源任务.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from camp import settings
from camp.solve.cache import atomic_write_json
from camp.task.contracts import CourseRef, JobSpec, TaskRef, now_iso

META_NAME = ".camp-task.json"
INVALID_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
RESERVED_NAMES = {
    "CON",
    "PRN",
    "AUX",
    "NUL",
    *(f"COM{i}" for i in range(1, 10)),
    *(f"LPT{i}" for i in range(1, 10)),
}
TEXT_EXTRA_KEYS = (
    "description",
    "requirement",
    "requirements",
    "content",
    "detail",
    "detail_text",
    "task_content",
    "body",
    "intro",
    "notice",
    "remark",
)
REQUIRED_PATTERNS = (
    r"提交.{0,12}(代码|源码|源代码|工程|项目)",
    r"上传.{0,12}(代码|源码|源代码|工程|项目)",
    r"(源代码|源码|代码文件|源文件|工程文件|工程源码|项目代码|项目源文件|源程序|代码压缩包|工程压缩包)",
    r"(?<![a-z])(qt|cmake|cmakelists|visual studio|vscode|keil|vivado|matlab)(?![a-z])",
    r"\.(cpp|cc|cxx|c|h|hpp|py|java|js|ts|cs|go|rs|pro|sln|vcxproj)(?![a-z0-9_])",
)
NOT_REQUIRED_PATTERNS = (
    r"(无需|不需要|不用|不必).{0,8}(代码|源码|源代码|工程|项目)",
    r"只.{0,6}(答案|文本|报告)",
)
EXPERIMENT_KINDS = {"experiment", "project", "lab"}


def sanitize_name(text: object, fallback: str = "未命名") -> str:
    """清理 Windows 文件名非法字符, 保留中文和常见符号."""
    value = INVALID_CHARS.sub("_", str(text or "")).strip(" .")
    value = re.sub(r"\s+", " ", value)
    if not value:
        return fallback
    if value.upper() in RESERVED_NAMES or value.upper().split(".")[0] in RESERVED_NAMES:
        value = f"_{value}"
    value = value[:80].rstrip(" .")
    return value or fallback


def homework_root(root: str | Path | None = None) -> Path:
    if root is not None:
        return Path(root).expanduser()
    return settings.homework_dir()


def _task_text(task: TaskRef) -> str:
    parts: list[str] = [
        task.title or "",
        task.task_type or "",
        task.kind or "",
        task.status_text or "",
    ]
    for key in TEXT_EXTRA_KEYS:
        value = task.extra.get(key)
        if isinstance(value, str):
            parts.append(value)
        elif isinstance(value, (list, tuple)):
            parts.extend(str(item) for item in value)
    return "\n".join(parts)


def _explicit_bool(task: TaskRef) -> bool | None:
    for key in ("needs_code", "requires_code", "keep_artifacts", "requires_project"):
        if key not in task.extra:
            continue
        value = task.extra.get(key)
        if value is None:
            continue
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return bool(value)
        text = str(value).strip().lower()
        if text in ("1", "true", "yes", "y", "on", "是", "需要", "保留"):
            return True
        if text in ("0", "false", "no", "n", "off", "否", "不需要", "丢弃"):
            return False
    return None


def is_experiment_task(task: TaskRef) -> bool:
    if (task.kind or "").strip().lower() in EXPERIMENT_KINDS:
        return True
    if task.extra.get("is_experiment") or task.extra.get("requires_project"):
        return True
    text = f"{task.title or ''} {task.task_type or ''}"
    return "实验" in text


def decide_keep_artifacts(task: TaskRef) -> bool | None:
    """判断是否保留过程产物.

    返回 True: 保留; False: 不保留; None: 实验类任务且描述不明确, 交给用户决定.
    """
    explicit = _explicit_bool(task)
    if explicit is not None:
        return explicit
    text = _task_text(task)
    for pattern in NOT_REQUIRED_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            return False
    for pattern in REQUIRED_PATTERNS:
        if re.search(pattern, text, re.IGNORECASE):
            return True
    if is_experiment_task(task):
        return None
    return False


def _meta_path(directory: Path) -> Path:
    return directory / META_NAME


def _read_meta(directory: Path) -> dict[str, Any]:
    path = _meta_path(directory)
    if not path.exists():
        return {}
    try:
        import json

        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _task_meta(course: CourseRef, task: TaskRef, existing: dict[str, Any] | None = None) -> dict[str, Any]:
    existing = existing or {}
    meta = {
        "platform": task.platform or course.platform,
        "course_id": str(course.course_id or task.course_id or ""),
        "course_name": course.name or "",
        "class_id": str(course.class_id or task.class_id or ""),
        "task_id": str(task.task_id or ""),
        "title": task.title or "",
        "kind": task.kind or "",
        "entry_url": task.entry_url or "",
        "created_at": existing.get("created_at") or now_iso(),
        "updated_at": now_iso(),
    }
    return meta


def _matches(meta: dict[str, Any], course: CourseRef, task: TaskRef) -> bool:
    if not meta:
        return False
    if str(meta.get("task_id") or "") != str(task.task_id or ""):
        return False
    if str(meta.get("platform") or "") != str(task.platform or course.platform):
        return False
    if str(meta.get("course_id") or "") != str(course.course_id or task.course_id or ""):
        return False
    return True


def _short_task_id(task_id: str) -> str:
    cleaned = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", str(task_id or ""))
    return cleaned[:8] or "task"


def resolve_assignment_dir(
    course: CourseRef,
    task: TaskRef,
    root: str | Path | None = None,
    create: bool = True,
) -> Path:
    """解析 <作业根>/<科目>/<作业名>/; 同名冲突时追加 task_id 后缀."""
    base_root = homework_root(root)
    subject = sanitize_name(course.name, "未分类")
    assignment = sanitize_name(task.title, f"任务_{task.task_id or 'unknown'}")
    subject_dir = base_root / subject
    candidate = subject_dir / assignment

    chosen: Path | None = None
    if not candidate.exists():
        chosen = candidate
    elif _matches(_read_meta(candidate), course, task):
        chosen = candidate
    else:
        suffix = _short_task_id(str(task.task_id or ""))
        candidate = subject_dir / f"{assignment}_{suffix}"
        index = 2
        while candidate.exists() and not _matches(_read_meta(candidate), course, task):
            candidate = subject_dir / f"{assignment}_{suffix}_{index}"
            index += 1
        chosen = candidate

    if create:
        chosen.mkdir(parents=True, exist_ok=True)
        meta = _task_meta(course, task, _read_meta(chosen) if _matches(_read_meta(chosen), course, task) else None)
        atomic_write_json(_meta_path(chosen), meta)
    return chosen


def preview_assignment_dir(
    course: CourseRef,
    task: TaskRef,
    root: str | Path | None = None,
) -> Path:
    return resolve_assignment_dir(course, task, root=root, create=False)


def artifacts_dir(workspace: Path) -> Path:
    return Path(workspace) / "artifacts"


def apply_artifact_decision(
    job: JobSpec,
    course: CourseRef,
    task: TaskRef,
    keep: bool,
    root: str | Path | None = None,
) -> Path | None:
    """把保留决策写入 JobSpec; 保留时创建作业文件夹并返回路径."""
    workspace: Path | None = None
    if keep:
        workspace = resolve_assignment_dir(course, task, root=root, create=True)
        job.workspace_dir = str(workspace)
        job.keep_artifacts = True
        job.env["CAMP_KEEP_ARTIFACTS"] = "1"
        job.env["CAMP_WORKSPACE_DIR"] = str(workspace)
    else:
        job.keep_artifacts = False
        job.env["CAMP_KEEP_ARTIFACTS"] = "0"
        job.env.pop("CAMP_WORKSPACE_DIR", None)
    return workspace
