"""导出 .ics 日程测试."""

from __future__ import annotations

import tempfile
import unittest
from datetime import date
from pathlib import Path
from unittest.mock import patch

from camp.output import exporter, ical


def sample_data() -> dict:
    return {
        "version": 1,
        "semester_start": "2026-08-31",
        "events": [
            {
                "id": 7,
                "title": "软件过程与项目管理",
                "weekday": 3,
                "weeks": [16],
                "start": "08:00",
                "end": "09:40",
                "place": "东1205",
                "teacher": "范勇",
                "source": "jwxt",
            },
            {
                "id": 25,
                "title": "数据结构综合设计 答辩",
                "date": "2026-12-17",
                "start": "14:00",
                "end": "17:40",
                "note": "带,分号;反斜杠\\换行\n测试",
            },
            {
                "id": 99,
                "title": "暂停的日程",
                "date": "2026-12-16",
                "start": "10:00",
                "end": "11:00",
                "paused": True,
            },
        ],
    }


class IcalTests(unittest.TestCase):
    def test_render_ics_contains_events_and_escapes_text(self) -> None:
        with patch("camp.data.agenda.semester.start", return_value=date(2026, 8, 31)):
            text = ical.render_ics(sample_data(), date(2026, 12, 14), days=7)

        self.assertTrue(text.startswith("BEGIN:VCALENDAR\r\n"))
        self.assertTrue(text.endswith("END:VCALENDAR\r\n"))
        self.assertEqual(text.count("BEGIN:VEVENT"), 2)
        self.assertNotIn("暂停的日程", text)
        self.assertIn("DTSTART;TZID=Asia/Shanghai:20261216T080000", text)
        self.assertIn("DTEND;TZID=Asia/Shanghai:20261216T094000", text)
        self.assertIn("SUMMARY:| 东1205 | 软件过程与项目管理 | 范勇", text)
        self.assertIn("LOCATION:东1205", text)
        self.assertIn("DESCRIPTION:教师: 范勇", text)
        self.assertIn("带\\,分号\\;反斜杠\\\\换行\\n测试", text)
        self.assertIn("UID:camp-7-20261216-0800@camp.local", text)
        self.assertEqual(text.replace("\r\n", "").count("\n"), 0)

    def test_lines_are_folded_within_75_octets(self) -> None:
        data = sample_data()
        data["events"][0]["title"] = "超长标题" * 30
        data["events"][0]["place"] = "很长的地点" * 20
        with patch("camp.data.agenda.semester.start", return_value=date(2026, 8, 31)):
            text = ical.render_ics(data, date(2026, 12, 14), days=7)
        for line in text.split("\r\n"):
            self.assertLessEqual(len(line.encode("utf-8")), 75)

    def test_export_schedule_ics_writes_file(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch("camp.data.agenda.semester.start", return_value=date(2026, 8, 31)):
                path = exporter.export_schedule_ics(
                    sample_data(), date(2026, 12, 14), days=7, out_dir=tmp
                )
            self.assertEqual(path.name, "日程_2026-12-14_2026-12-20.ics")
            self.assertTrue(path.exists())
            self.assertIn(b"BEGIN:VCALENDAR", path.read_bytes())

    def test_export_radicale_calendar_replaces_rolling_window(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            collection = Path(tmp) / "camp-calendar"
            with patch("camp.data.agenda.semester.start", return_value=date(2026, 8, 31)):
                result = exporter.export_radicale_calendar(
                    sample_data(), date(2026, 12, 14), days=7, collection_dir=collection
                )
                self.assertEqual(result["events"], 2)
                names = sorted(p.name for p in collection.glob("camp-*.ics"))
                self.assertEqual(names, result["files"])
                self.assertTrue((collection / ".Radicale.props").exists())
                stale = collection / "camp-999-20260101-0900.ics"
                stale.write_text("x", encoding="utf-8")
                exporter.export_radicale_calendar(
                    sample_data(), date(2026, 12, 14), days=7, collection_dir=collection
                )
                self.assertFalse(stale.exists())

    def test_export_feed_ics_fixed_name(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            with patch("camp.data.agenda.semester.start", return_value=date(2026, 8, 31)):
                path = exporter.export_feed_ics(
                    sample_data(), date(2026, 12, 14), days=14, out_dir=tmp
                )
            self.assertEqual(path.name, "feed.ics")
            text = path.read_text(encoding="utf-8")
            self.assertIn("BEGIN:VCALENDAR", text)
            self.assertIn("软件过程与项目管理", text)
            self.assertIn("数据结构综合设计 答辩", text)

    def test_export_board_markdown_creates_seven_day_cards(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            stale = Path(tmp) / "未来14天日程.md"
            stale.write_text("old", encoding="utf-8")
            old_card = Path(tmp) / "01 今天.md"
            old_card.write_text("old", encoding="utf-8")
            with patch("camp.data.agenda.semester.start", return_value=date(2026, 8, 31)):
                paths = exporter.export_board_markdown(
                    sample_data(), date(2026, 12, 14), days=7, out_dir=tmp
                )
            self.assertEqual(len(paths), 7)
            self.assertEqual(paths[0].name, "12.14 周一.md")
            self.assertEqual(paths[-1].name, "12.20 周日.md")
            self.assertFalse(stale.exists())
            self.assertFalse(old_card.exists())
            today_text = paths[0].read_text(encoding="utf-8")
            self.assertNotIn("12-14", today_text)
            self.assertIn("无安排", today_text)
            self.assertIn("软件过程与项目管理", paths[2].read_text(encoding="utf-8"))
            self.assertIn("数据结构综合设计 答辩", paths[3].read_text(encoding="utf-8"))
            # 今天的卡片 mtime 最新, 保证小组件默认排序在最上面
            self.assertGreater(paths[0].stat().st_mtime, paths[1].stat().st_mtime)


if __name__ == "__main__":
    unittest.main()
