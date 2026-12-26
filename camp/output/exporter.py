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


def _semantic_lines(text: str) -> list[str]:
    """去掉每次生成都会变化的 DTSTAMP 行, 只保留日程语义内容."""
    return [
        line
        for line in text.replace("\r\n", "\n").splitlines()
        if not line.startswith("DTSTAMP:")
    ]


def _ics_unchanged(path: Path, text: str) -> bool:
    """已有文件和待写入内容语义一致时返回 True, 避免无谓重写和同步抖动."""
    if not path.exists():
        return False
    try:
        existing = path.read_text(encoding="utf-8")
    except OSError:
        return False
    return _semantic_lines(existing) == _semantic_lines(text)


def export_radicale_calendar(
    data: dict,
    start=None,
    days: int = 14,
    collection_dir: str | Path | None = None,
) -> dict:
    """把 start 起 days 天内的每个日程写成 Radicale 单事件 .ics 文件.

    只覆盖 camp-*.ics, 并删除滚动窗口外不再存在的旧事件文件.
    """
    from camp import settings
    from camp.output import ical

    start = start or date.today()
    count = max(1, int(days))
    collection = Path(collection_dir) if collection_dir else settings.radicale_calendar_dir()
    collection.mkdir(parents=True, exist_ok=True)
    props = collection / ".Radicale.props"
    if not props.exists():
        props.write_text('{"tag": "VCALENDAR"}', encoding="utf-8")

    written: set[str] = set()
    event_count = 0
    for offset in range(count):
        day = start + timedelta(days=offset)
        for event in agenda.events_on(data, day):
            rendered = ical.render_event_ics(event, day)
            if rendered is None:
                continue
            name, text = rendered
            dest = collection / name
            written.add(name)
            event_count += 1
            if _ics_unchanged(dest, text):
                continue
            tmp = collection / f".{name}.tmp"
            tmp.write_bytes(text.encode("utf-8"))
            tmp.replace(dest)

    removed = 0
    for old in collection.glob("camp-*.ics"):
        if old.name not in written:
            try:
                old.unlink()
                removed += 1
            except OSError:
                pass
    return {
        "collection": str(collection),
        "events": event_count,
        "removed": removed,
        "files": sorted(written),
    }

def export_feed_ics(
    data: dict,
    start=None,
    days: int = 14,
    out_dir: str | Path | None = None,
) -> Path:
    """写固定文件名 feed.ics, 用于 GitHub Pages/网盘等静态托管订阅."""
    from camp import settings
    from camp.output import ical

    start = start or date.today()
    count = max(1, int(days))
    out = Path(out_dir) if out_dir else settings.publish_dir()
    out.mkdir(parents=True, exist_ok=True)
    path = out / "feed.ics"
    text = ical.render_ics(data, start, count, title="校园日程")
    if not _ics_unchanged(path, text):
        tmp = out / ".feed.ics.tmp"
        tmp.write_bytes(text.encode("utf-8"))
        tmp.replace(path)
    return path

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
