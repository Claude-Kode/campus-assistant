"""多平台任务执行层公共契约.

平台无关层只依赖这里的数据结构和协议; 平台差异全部封装在
camp/adapters/<platform>/task_adapter.py 中.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Protocol, runtime_checkable


class TaskError(RuntimeError):
    """任务层通用平台错误."""


class TaskNeedsLogin(TaskError):
    """登录态失效, 需要人工登录."""


@runtime_checkable
class PlatformTaskAdapter(Protocol):
    """深层任务平台适配器协议."""

    platform: str
    display_name: str
    data_root: Path
    runnable_kinds: tuple[str, ...]

    def list_courses(self, ctx: "TaskContext") -> "CourseListResult":
        ...

    def select_courses(self, courses: list["CourseRef"], selector: str) -> list["CourseRef"]:
        ...

    def list_tasks(self, ctx: "TaskContext", course: "CourseRef") -> "TaskSnapshot":
        ...

    def validate_task_scope(self, course: "CourseRef", task: "TaskRef") -> bool:
        ...

    def run_dir(self, course: "CourseRef") -> Path:
        ...

    def build_job(
        self,
        ctx: "TaskContext",
        course: "CourseRef",
        task: "TaskRef",
        run_dir: Path,
    ) -> "JobSpec":
        ...

    def verify_interactive(self, ctx: "TaskContext", timeout: float) -> dict[str, Any]:
        """打开有头浏览器供人工核验: 科目选择 -> 点开一个具体作业内容."""
        ...


def now_iso() -> str:
    return datetime.now().isoformat(timespec="seconds")


def _slug(text: str) -> str:
    import re

    slug = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff_-]+", "_", text or "").strip("_")
    return slug or "course"


@dataclass
class CourseRef:
    platform: str
    index: int
    name: str
    course_id: str = ""
    class_id: str = ""
    teacher: str = ""
    school: str = ""
    entry_url: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def key(self) -> str:
        if self.course_id and self.class_id:
            return f"{self.course_id}_{self.class_id}"
        if self.course_id:
            return str(self.course_id)
        return _slug(self.name)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "index": self.index,
            "name": self.name,
            "course_id": self.course_id,
            "class_id": self.class_id,
            "teacher": self.teacher,
            "school": self.school,
            "entry_url": self.entry_url,
        }
        for key, value in self.extra.items():
            if key not in data:
                data[key] = value
        return data

    @classmethod
    def from_dict(cls, platform: str, data: dict[str, Any]) -> "CourseRef":
        data = dict(data or {})
        known = {"index", "name", "course_id", "class_id", "teacher", "school", "entry_url"}
        extra = {k: v for k, v in data.items() if k not in known and k not in ("platform",)}
        return cls(
            platform=platform,
            index=int(data.get("index") or 0),
            name=str(data.get("name") or ""),
            course_id=str(data.get("course_id") or ""),
            class_id=str(data.get("class_id") or ""),
            teacher=str(data.get("teacher") or ""),
            school=str(data.get("school") or ""),
            entry_url=str(data.get("entry_url") or ""),
            extra=extra,
        )


@dataclass
class TaskRef:
    platform: str
    task_id: str
    index: int
    kind: str = "other"
    title: str = ""
    entry_url: str = ""
    actionable: bool = False
    skip_reason: str = ""
    course_id: str = ""
    class_id: str = ""
    tab: str = ""
    task_type: str = ""
    status_text: str = ""
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "index": self.index,
            "task_id": self.task_id,
            "title": self.title,
            "task_type": self.task_type,
            "course_id": self.course_id,
            "class_id": self.class_id,
            "kind": self.kind,
            "tab": self.tab,
            "status_text": self.status_text,
            "actionable": bool(self.actionable),
            "skip_reason": self.skip_reason,
            "detail_url": self.entry_url,
        }
        for key, value in self.extra.items():
            if key not in data:
                data[key] = value
        return data

    @classmethod
    def from_dict(cls, platform: str, data: dict[str, Any]) -> "TaskRef":
        data = dict(data or {})
        known = {
            "index",
            "task_id",
            "title",
            "task_type",
            "course_id",
            "class_id",
            "kind",
            "tab",
            "status_text",
            "actionable",
            "skip_reason",
            "detail_url",
            "entry_url",
        }
        extra = {k: v for k, v in data.items() if k not in known}
        return cls(
            platform=platform,
            task_id=str(data.get("task_id") or ""),
            index=int(data.get("index") or 0),
            kind=str(data.get("kind") or "other"),
            title=str(data.get("title") or ""),
            entry_url=str(data.get("detail_url") or data.get("entry_url") or ""),
            actionable=bool(data.get("actionable")),
            skip_reason=str(data.get("skip_reason") or ""),
            course_id=str(data.get("course_id") or ""),
            class_id=str(data.get("class_id") or ""),
            tab=str(data.get("tab") or ""),
            task_type=str(data.get("task_type") or ""),
            status_text=str(data.get("status_text") or ""),
            extra=extra,
        )


@dataclass
class TaskSnapshot:
    platform: str
    fetched_at: str
    course: CourseRef
    tasks: list[TaskRef] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return len(self.tasks)

    @property
    def unfinished(self) -> int:
        return sum(1 for t in self.tasks if t.tab == "未完成")

    @property
    def done(self) -> int:
        return sum(1 for t in self.tasks if t.tab == "已完成")

    @property
    def actionable(self) -> int:
        return sum(1 for t in self.tasks if t.actionable)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "platform": self.platform,
            "fetched_at": self.fetched_at,
            "course": self.course.to_dict(),
        }
        for key, value in self.extra.items():
            if key not in data and key not in ("total", "unfinished", "done", "actionable", "tasks"):
                data[key] = value
        data.update(
            {
                "total": self.total,
                "unfinished": self.unfinished,
                "done": self.done,
                "actionable": self.actionable,
                "tasks": [t.to_dict() for t in self.tasks],
            }
        )
        return data

    @classmethod
    def from_dict(cls, platform: str, data: dict[str, Any]) -> "TaskSnapshot":
        data = dict(data or {})
        base = {"platform", "fetched_at", "course", "total", "unfinished", "done", "actionable", "tasks"}
        extra = {k: v for k, v in data.items() if k not in base}
        course = CourseRef.from_dict(platform, data.get("course") or {})
        tasks = [TaskRef.from_dict(platform, t) for t in (data.get("tasks") or []) if isinstance(t, dict)]
        return cls(
            platform=str(data.get("platform") or platform),
            fetched_at=str(data.get("fetched_at") or ""),
            course=course,
            tasks=tasks,
            extra=extra,
        )


@dataclass
class CourseListResult:
    platform: str
    entry_url: str
    fetched_at: str
    account: dict[str, Any] = field(default_factory=dict)
    courses: list[CourseRef] = field(default_factory=list)
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = {
            "platform": self.platform,
            "entry_url": self.entry_url,
            "fetched_at": self.fetched_at,
            "account": self.account,
            "courses": [c.to_dict() for c in self.courses],
        }
        for key, value in self.extra.items():
            if key not in data:
                data[key] = value
        return data

    @classmethod
    def from_dict(cls, platform: str, data: dict[str, Any]) -> "CourseListResult":
        data = dict(data or {})
        base = {"platform", "entry_url", "fetched_at", "account", "courses"}
        extra = {k: v for k, v in data.items() if k not in base}
        courses = [CourseRef.from_dict(platform, c) for c in (data.get("courses") or []) if isinstance(c, dict)]
        return cls(
            platform=str(data.get("platform") or platform),
            entry_url=str(data.get("entry_url") or ""),
            fetched_at=str(data.get("fetched_at") or ""),
            account=dict(data.get("account") or {}),
            courses=courses,
            extra=extra,
        )


def state_label(state: dict[str, Any] | None) -> str:
    """把 worker 状态文件映射为统一标签 (语义与旧 runner._state_label 一致)."""
    if not state:
        return "pending"
    status = str(state.get("status") or "").strip()
    if status in ("done", "failed", "not_submitted"):
        return status
    if status in ("starting", "entered_exam", "ai_running", "answering", "entered_page", "running"):
        return "running"
    if state.get("submitted") is True:
        return "done"
    return status or "unknown"


@dataclass
class TaskState:
    platform: str
    task_id: str
    status: str
    raw_status: str = ""
    submitted: bool = False
    started_at: str = ""
    updated_at: str = ""
    finished_at: str = ""
    error: str = ""
    artifacts: list[str] = field(default_factory=list)
    workspace_dir: str = ""
    keep_artifacts: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def from_raw(
        cls,
        platform: str,
        task_id: str,
        raw: dict[str, Any] | None,
        run_dir: Path | None = None,
    ) -> "TaskState":
        raw = dict(raw or {})
        artifacts: list[str] = []
        if run_dir is not None and run_dir.exists():
            prefix = f"task_{task_id}_"
            try:
                artifacts = sorted(
                    str(p)
                    for p in run_dir.iterdir()
                    if p.is_file() and p.name.startswith(prefix)
                )
            except Exception:
                artifacts = []
        known = {
            "status",
            "submitted",
            "started_at",
            "updated_at",
            "finished_at",
            "error",
            "workspace_dir",
            "keep_artifacts",
        }
        return cls(
            platform=platform,
            task_id=str(task_id),
            status=state_label(raw),
            raw_status=str(raw.get("status") or ""),
            submitted=raw.get("submitted") is True,
            started_at=str(raw.get("started_at") or ""),
            updated_at=str(raw.get("updated_at") or ""),
            finished_at=str(raw.get("finished_at") or ""),
            error=str(raw.get("error") or ""),
            artifacts=artifacts,
            workspace_dir=str(raw.get("workspace_dir") or ""),
            keep_artifacts=raw.get("keep_artifacts") is True,
            extra={k: v for k, v in raw.items() if k not in known},
        )

    def to_dict(self) -> dict[str, Any]:
        data: dict[str, Any] = dict(self.extra)
        data.update(
            {
                "status": self.raw_status or self.status,
                "submitted": bool(self.submitted),
                "updated_at": self.updated_at,
            }
        )
        if self.started_at:
            data["started_at"] = self.started_at
        if self.finished_at:
            data["finished_at"] = self.finished_at
        if self.error:
            data["error"] = self.error
        if self.workspace_dir:
            data["workspace_dir"] = self.workspace_dir
        if self.keep_artifacts:
            data["keep_artifacts"] = True
        return data


@dataclass
class TaskContext:
    platform: str
    state_file: str = ""
    headed: bool = False
    account: dict[str, Any] = field(default_factory=dict)
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass
class JobSpec:
    task_id: str
    index: int
    kind: str
    title: str
    cmd: list[str]
    env: dict[str, str]
    run_dir: str
    workspace_dir: str = ""
    keep_artifacts: bool = False

    def to_dict(self) -> dict[str, Any]:
        data = {
            "task_id": self.task_id,
            "index": self.index,
            "kind": self.kind,
            "title": self.title,
            "cmd": list(self.cmd),
            "env": dict(self.env),
            "run_dir": self.run_dir,
        }
        if self.workspace_dir:
            data["workspace_dir"] = self.workspace_dir
        if self.keep_artifacts:
            data["keep_artifacts"] = True
        return data
