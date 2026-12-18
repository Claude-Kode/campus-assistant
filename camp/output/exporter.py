"""把日程 / 课表 导出成 md + png.

日程按天为单位导出任意天数: 默认主存档放 data/out/schedule/<日期范围>/, 图片额外复制一份到桌面.
"""

from __future__ import annotations

import shutil
from datetime import date, timedelta
from pathlib import Path

from playwright.sync_api import sync_playwright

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


def _copy_image_to_desktop(path: Path) -> Path:
    desk = desktop_dir()
    target = desk / path.name
    shutil.copy2(path, target)
    return target


def _shot_card(page, path: Path, jpeg: bool = False) -> None:
    """只截卡片区域加 36px 留白, 避免底部大片空白.

    注意 clip 不会超出视口, 所以先把视口高度拉到卡片高度, 再截.
    """
    box = page.evaluate(
        """() => {
          const el = document.querySelector('.card');
          const r = el.getBoundingClientRect();
          return {x: r.x, y: r.y, w: r.width, h: r.height};
        }"""
    )
    pad = 36
    width = page.viewport_size["width"] if page.viewport_size else 1200
    need = int(box["y"] + box["h"] + pad)
    if need > (page.viewport_size["height"] if page.viewport_size else 800):
        page.set_viewport_size({"width": width, "height": need})
        page.wait_for_timeout(200)

    clip = {
        "x": max(box["x"] - pad, 0),
        "y": max(box["y"] - pad, 0),
        "width": box["w"] + pad * 2,
        "height": box["h"] + pad * 2,
    }
    kwargs: dict = {"path": str(path), "clip": clip, "full_page": True}
    if jpeg:
        kwargs.update(type="jpeg", quality=92)
    page.screenshot(**kwargs)


def export_schedule(
    data: dict,
    start=None,
    days: int = 1,
    out_dir: str | Path | None = None,
    copy_desktop: bool = True,
) -> tuple[Path, Path]:
    """按天导出任意天数日程: 写 md + png, 默认归档并把图片复制到桌面.

    start 默认今天, days 默认 1 天; 每天独立成一个 section.
    """
    start = start or date.today()
    count = max(1, int(days))
    end = start + timedelta(days=count - 1)
    if count == 1:
        stem = f"日程_{start:%Y-%m-%d}"
    else:
        stem = f"日程_{start:%Y-%m-%d}_{end:%Y-%m-%d}"

    if out_dir:
        out = Path(out_dir).expanduser()
        archive = False
    else:
        out = archive_dir(stem)
        archive = True
    out.mkdir(parents=True, exist_ok=True)

    md_path = out / f"{stem}.md"
    png_path = out / f"{stem}.png"

    title = "日程"
    md_path.write_text(
        agenda.render_days_markdown(data, start, count, title=title),
        encoding="utf-8",
    )
    html = agenda.render_days_html(data, start, count, title=title)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1000, "height": 800}, device_scale_factor=2)
        page.set_content(html, wait_until="load")
        page.wait_for_timeout(500)
        _shot_card(page, png_path)
        browser.close()

    if archive and copy_desktop:
        _copy_image_to_desktop(png_path)
    return md_path, png_path


def export_week(data: dict, anchor=None, out_dir=None, copy_desktop: bool = True) -> tuple[Path, Path]:
    """兼容旧调用: 导出 anchor 所在周的 7 天日程."""
    anchor = anchor or date.today()
    monday, _ = agenda.week_bounds(anchor)
    return export_schedule(data, start=monday, days=7, out_dir=out_dir, copy_desktop=copy_desktop)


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
            tmp = collection / f".{name}.tmp"
            tmp.write_bytes(text.encode("utf-8"))
            tmp.replace(collection / name)
            written.add(name)
            event_count += 1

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
    tmp = out / ".feed.ics.tmp"
    tmp.write_bytes(text.encode("utf-8"))
    tmp.replace(path)
    return path


def export_board_markdown(
    data: dict,
    start=None,
    days: int = 7,
    out_dir: str | Path | None = None,
) -> list[Path]:
    """按天写未来 N 天的卡片 Markdown, 供手机笔记小组件展示.

    卡片标题为 XX.XX 周几, 内容只写当天日程; 文件 mtime 从今天起递减,
    保证小组件按修改时间倒序排列时今天永远在最上面.
    """
    import os
    import re
    import time

    from camp import settings

    start = start or date.today()
    count = min(max(1, int(days)), 7)
    out = Path(out_dir) if out_dir else settings.board_dir()
    out.mkdir(parents=True, exist_ok=True)
    for old in out.glob("*.md"):
        if (
            old.name.startswith("未来")
            or re.match(r"^\d{2} ", old.name)
            or re.match(r"^\d{2}\.\d{2} .+\.md$", old.name)
        ):
            try:
                old.unlink()
            except OSError:
                pass

    paths: list[Path] = []
    base_ts = time.time()
    for offset in range(count):
        day = start + timedelta(days=offset)
        title = f"{day:%m.%d} {agenda.WEEKDAY_NAMES[day.weekday()]}"
        events = agenda.events_on(data, day)
        lines: list[str] = []
        if not events:
            lines.append("无安排")
        else:
            for event in events:
                begin = str(event.get("start") or "")
                finish = str(event.get("end") or "")
                clock = f"{begin}-{finish}" if finish else begin
                parts = [clock, str(event.get("title") or "")]
                if event.get("place"):
                    parts.append(str(event["place"]))
                label = event.get("teacher") or event.get("extra") or ""
                if label:
                    parts.append(str(label))
                lines.append("- " + " ".join(part for part in parts if part))
        path = out / f"{title}.md"
        tmp = out / f".{path.name}.tmp"
        tmp.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
        tmp.replace(path)
        ts = base_ts - offset
        os.utime(path, (ts, ts))
        paths.append(path)
    return paths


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
    copy_desktop: bool = True,
) -> tuple[Path, Path]:
    """写 {stem}.md / {stem}.png, 返回两个路径.

    给了 archive_name 且没指定 out_dir 时, 存到 data/out/schedule/<archive_name>/,
    并把图片复制一份到桌面.
    """
    from camp.output import grid

    archive = False
    if out_dir:
        out = Path(out_dir).expanduser()
    elif archive_name:
        out = archive_dir(archive_name)
        archive = True
    else:
        out = desktop_dir()
    out.mkdir(parents=True, exist_ok=True)

    md_path = out / f"{stem}.md"
    png_path = out / f"{stem}.png"

    if layout == "v":
        md_path.write_text(
            grid.render_markdown_vertical(theory, labs, title, extras, pending, dates),
            encoding="utf-8",
        )
        html = grid.render_html_vertical(theory, labs, title, extras, pending, dates)
        width = 820
    else:
        md_path.write_text(
            grid.render_markdown(theory, labs, title, extras, pending), encoding="utf-8"
        )
        html = grid.render_html(theory, labs, title, extras, pending)
        width = 1330

    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(
            viewport={"width": width, "height": 900}, device_scale_factor=2
        )
        page.set_content(html, wait_until="load")
        page.wait_for_timeout(500)
        _shot_card(page, png_path)
        browser.close()

    if archive and copy_desktop:
        _copy_image_to_desktop(png_path)
    return md_path, png_path


def export_scores(
    rows: list[dict],
    fetched_at: str,
    out_dir: str | Path | None = None,
) -> tuple[Path, Path]:
    """写 成绩单.md / 成绩单.jpg, 返回两个路径."""
    from camp.adapters.jwxt import scores

    out = Path(out_dir).expanduser() if out_dir else desktop_dir()
    out.mkdir(parents=True, exist_ok=True)

    md_path = out / "成绩单.md"
    jpg_path = out / "成绩单.jpg"

    md_path.write_text(scores.render_markdown(rows), encoding="utf-8")

    html = scores.render_html(rows, fetched_at)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1160, "height": 800}, device_scale_factor=2)
        page.set_content(html, wait_until="load")
        page.wait_for_timeout(500)
        _shot_card(page, jpg_path, jpeg=True)
        browser.close()

    return md_path, jpg_path


def export_courses(
    data: dict,
    out_dir: str | Path | None = None,
) -> tuple[Path, Path]:
    """写 课程总表.md / 课程总表.jpg, 返回两个路径."""
    from camp.adapters.jwxt import courses

    out = Path(out_dir).expanduser() if out_dir else desktop_dir()
    out.mkdir(parents=True, exist_ok=True)

    md_path = out / "课程总表.md"
    jpg_path = out / "课程总表.jpg"

    md_path.write_text(courses.render_markdown(data), encoding="utf-8")

    html = courses.render_html(data)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1280, "height": 800}, device_scale_factor=2)
        page.set_content(html, wait_until="load")
        page.wait_for_timeout(500)
        _shot_card(page, jpg_path, jpeg=True)
        browser.close()

    return md_path, jpg_path


def export_exams(
    week: str,
    exams: list[dict],
    fetched_at: str,
    out_dir: str | Path | None = None,
) -> tuple[Path, Path]:
    """写 考试安排.md / 考试安排.jpg, 返回两个路径."""
    from camp.adapters.jwxt import exams as exam_mod

    out = Path(out_dir).expanduser() if out_dir else desktop_dir()
    out.mkdir(parents=True, exist_ok=True)

    md_path = out / "考试安排.md"
    jpg_path = out / "考试安排.jpg"

    md_path.write_text(exam_mod.render_markdown(week, exams, fetched_at), encoding="utf-8")

    html = exam_mod.render_exam_html(week, exams, fetched_at)
    with sync_playwright() as pw:
        browser = pw.chromium.launch()
        page = browser.new_page(viewport={"width": 1180, "height": 800}, device_scale_factor=2)
        page.set_content(html, wait_until="load")
        page.wait_for_timeout(500)
        _shot_card(page, jpg_path, jpeg=True)
        browser.close()

    return md_path, jpg_path
