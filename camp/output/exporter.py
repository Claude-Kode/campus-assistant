"""日程 / 课表等文本导出.

只生成 Markdown 和 iCalendar (.ics), 不再生成 png / jpg 图片.
"""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path

from camp.data import agenda
from camp.config import DATA_DIR


def desktop_dir() -> Path:
    from camp import settings

    configured = settings.export_dir()
    if configured:
        configured.mkdir(parents=True, exist_ok=True)
        return configured
    home = Path.home()
    for candidate in (home / "Desktop", home / "OneDrive" / "Desktop"):
        if candidate.exists():
            return candidate
    target = home / "Desktop"
    target.mkdir(parents=True, exist_ok=True)
    return target


def archive_dir(name: str) -> Path:
    """一次生成一个文件夹: data/out/schedule/<name>/."""
    path = DATA_DIR / "out" / "schedule" / name
    path.mkdir(parents=True, exist_ok=True)
    return path

def export_schedule(
    data: dict,
    start=None,
    days: int = 1,
    out_dir: str | Path | None = None,
) -> Path:
    """导出未来几天的日程 Markdown, 默认归档到 data/out/schedule."""
    start = start or date.today()
    count = max(1, int(days))
    end = start + timedelta(days=count - 1)
    if count == 1:
        stem = f"日程_{start:%Y-%m-%d}"
    else:
        stem = f"日程_{start:%Y-%m-%d}_{end:%Y-%m-%d}"

    if out_dir:
        out = Path(out_dir).expanduser()
    else:
        out = archive_dir(stem)
    out.mkdir(parents=True, exist_ok=True)

    md_path = out / f"{stem}.md"
    md_path.write_text(
        agenda.render_days_markdown(data, start, count, title="日程"),
        encoding="utf-8",
    )
    return md_path


def export_schedule_ics(
    data: dict,
    start=None,
    days: int = 1,
    out_dir: str | Path | None = None,
) -> Path:
    """按天导出日程 .ics 文件, 可导入手机系统日历."""
    from camp.output import ical

    start = start or date.today()
    count = max(1, int(days))
    end = start + timedelta(days=count - 1)
    if count == 1:
        stem = f"日程_{start:%Y-%m-%d}"
    else:
        stem = f"日程_{start:%Y-%m-%d}_{end:%Y-%m-%d}"

    if out_dir:
        out = Path(out_dir).expanduser()
    else:
        out = archive_dir(stem)
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{stem}.ics"
    path.write_bytes(ical.render_ics(data, start, count).encode("utf-8"))
    return path

def export_grid(
    theory: list[dict],
    labs: list[dict],
    out_dir: str | Path | None = None,
    title: str = "课表",
    stem: str = "课表",
    extras: list[dict] | None = None,
    pending: list[str] | None = None,
    layout: str = "v",
    dates: list[str] | None = None,
    archive_name: str | None = None,
) -> Path:
    """导出课表 Markdown."""
    from camp.output import grid

    if out_dir:
        out = Path(out_dir).expanduser()
    elif archive_name:
        out = archive_dir(archive_name)
    else:
        out = desktop_dir()
    out.mkdir(parents=True, exist_ok=True)

    md_path = out / f"{stem}.md"
    if layout == "v":
        md_path.write_text(
            grid.render_markdown_vertical(theory, labs, title, extras, pending, dates),
            encoding="utf-8",
        )
    else:
        md_path.write_text(
            grid.render_markdown(theory, labs, title, extras, pending),
            encoding="utf-8",
        )
    return md_path


def export_scores(
    rows: list[dict],
    fetched_at: str,
    out_dir: str | Path | None = None,
) -> Path:
    """导出成绩单 Markdown."""
    from camp.adapters.jwxt import scores

    out = Path(out_dir).expanduser() if out_dir else desktop_dir()
    out.mkdir(parents=True, exist_ok=True)
    md_path = out / "成绩单.md"
    md_path.write_text(scores.render_markdown(rows), encoding="utf-8")
    return md_path


def export_courses(
    data: dict,
    out_dir: str | Path | None = None,
) -> Path:
    """导出课程总表 Markdown."""
    from camp.adapters.jwxt import courses

    out = Path(out_dir).expanduser() if out_dir else desktop_dir()
    out.mkdir(parents=True, exist_ok=True)
    md_path = out / "课程总表.md"
    md_path.write_text(courses.render_markdown(data), encoding="utf-8")
    return md_path


def export_exams(
    week: str,
    exams: list[dict],
    fetched_at: str,
    out_dir: str | Path | None = None,
) -> Path:
    """导出考试安排 Markdown."""
    from camp.adapters.jwxt import exams as exam_mod

    out = Path(out_dir).expanduser() if out_dir else desktop_dir()
    out.mkdir(parents=True, exist_ok=True)
    md_path = out / "考试安排.md"
    md_path.write_text(
        exam_mod.render_markdown(week, exams, fetched_at),
        encoding="utf-8",
    )
    return md_path
