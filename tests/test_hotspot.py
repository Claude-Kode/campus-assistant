"""热点日程服务测试."""

from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from datetime import date, datetime
from unittest.mock import patch

from camp.hotspot import server


class HotspotTests(unittest.TestCase):
    def test_build_state_groups_events_by_day(self) -> None:
        data = {
            "version": 1,
            "semester_start": "2026-08-31",
            "events": [
                {
                    "id": 1,
                    "title": "睡觉",
                    "date": "2026-12-29",
                    "start": "10:00",
                    "end": "11:40",
                },
                {
                    "id": 2,
                    "title": "算法",
                    "weekday": 2,
                    "weeks": [17, 18],
                    "start": "08:00",
                    "end": "09:40",
                    "place": "东1",
                    "teacher": "杨",
                },
                {
                    "id": 3,
                    "title": "停课的",
                    "date": "2026-12-29",
                    "start": "15:00",
                    "end": "16:00",
                    "paused": True,
                },
            ],
        }
        with patch("camp.data.agenda.semester.start", return_value=date(2026, 8, 31)):
            state = server.build_state(
                days=5,
                today=date(2026, 12, 26),
                data=data,
                now=datetime(2026, 12, 26, 18, 0),
            )
        self.assertTrue(state["ok"])
        self.assertEqual(state["today"], "2026-12-26")
        self.assertEqual(state["weekday"], "周六")
        self.assertEqual(state["week"], 17)
        self.assertEqual(len(state["days"]), 5)
        today = state["days"][0]
        self.assertTrue(today["is_today"])
        self.assertEqual(today["events"], [])
        day29 = state["days"][3]
        self.assertEqual(day29["date"], "2026-12-29")
        self.assertEqual(day29["weekday"], "周二")
        self.assertEqual(day29["week"], 18)
        titles = [event["title"] for event in day29["events"]]
        self.assertEqual(titles, ["算法", "睡觉"])
        self.assertEqual(day29["events"][0]["place"], "东1")
        self.assertEqual(day29["events"][1]["end"], "11:40")

    def test_build_state_limits_days(self) -> None:
        data = {"version": 1, "events": []}
        with patch("camp.data.agenda.semester.start", return_value=date(2026, 8, 31)):
            state = server.build_state(days=999, today=date(2026, 12, 26), data=data)
        self.assertEqual(len(state["days"]), 60)

    def test_discovery_reply(self) -> None:
        reply = server.discovery_reply(b"CAMP_DISCOVER", "192.168.1.5", 8766)
        self.assertIsNotNone(reply)
        payload = json.loads(reply.decode("utf-8"))
        self.assertTrue(payload["ok"])
        self.assertEqual(payload["ip"], "192.168.1.5")
        self.assertEqual(payload["port"], 8766)
        self.assertIsNone(server.discovery_reply(b"OTHER", "192.168.1.5", 8766))

    def test_http_endpoints(self) -> None:
        stop_event = threading.Event()
        httpd = server.HotspotServer(("127.0.0.1", 0), server.HotspotHandler, stop_event)
        thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            port = httpd.server_address[1]
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                health = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(health["ok"])
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/state?days=1", timeout=5) as resp:
                payload = json.loads(resp.read().decode("utf-8"))
            self.assertTrue(payload["ok"])
            self.assertEqual(len(payload["days"]), 1)
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(f"http://127.0.0.1:{port}/", timeout=5)
            self.assertEqual(ctx.exception.code, 404)
        finally:
            stop_event.set()
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=3)

    def test_update_and_delete_event_api(self) -> None:
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            cal_path = Path(tmp) / "calendar.json"
            cal_path.write_text(
                json.dumps(
                    {
                        "version": 1,
                        "semester_start": "2026-08-31",
                        "events": [
                            {
                                "id": 1,
                                "title": "旧标题",
                                "date": "2026-12-31",
                                "start": "10:00",
                                "end": "11:40",
                                "place": "旧地点",
                            }
                        ],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )
            stop_event = threading.Event()
            with patch.object(server.agenda, "PATH", cal_path):
                httpd = server.HotspotServer(("127.0.0.1", 0), server.HotspotHandler, stop_event)
                thread = threading.Thread(
                    target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
                )
                thread.start()
                try:
                    port = httpd.server_address[1]
                    body = json.dumps(
                        {"title": "新标题", "time": "09:00-10:30", "place": "新地点"}
                    ).encode("utf-8")
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/events/1",
                        data=body,
                        method="POST",
                        headers={"Content-Type": "application/json"},
                    )
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        payload = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(payload["ok"])
                    self.assertEqual(payload["event"]["title"], "新标题")
                    self.assertEqual(payload["event"]["start"], "09:00")
                    self.assertEqual(payload["event"]["end"], "10:30")
                    saved = json.loads(cal_path.read_text(encoding="utf-8"))
                    self.assertEqual(saved["events"][0]["title"], "新标题")
                    self.assertEqual(saved["events"][0]["place"], "新地点")

                    bad = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/events/1",
                        data=json.dumps({"title": ""}).encode("utf-8"),
                        method="POST",
                        headers={"Content-Type": "application/json"},
                    )
                    with self.assertRaises(urllib.error.HTTPError) as err:
                        urllib.request.urlopen(bad, timeout=5)
                    self.assertEqual(err.exception.code, 400)

                    delete_req = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/events/1", method="DELETE"
                    )
                    with urllib.request.urlopen(delete_req, timeout=5) as resp:
                        deleted = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(deleted["ok"])
                    saved = json.loads(cal_path.read_text(encoding="utf-8"))
                    self.assertEqual(saved["events"], [])
                finally:
                    stop_event.set()
                    httpd.shutdown()
                    httpd.server_close()
                    thread.join(timeout=3)

    def test_create_event_api(self) -> None:
        import tempfile
        from pathlib import Path

        with tempfile.TemporaryDirectory() as tmp:
            cal_path = Path(tmp) / "calendar.json"
            cal_path.write_text(
                json.dumps({"version": 1, "semester_start": "2026-08-31", "events": []}),
                encoding="utf-8",
            )
            stop_event = threading.Event()
            with patch.object(server.agenda, "PATH", cal_path):
                httpd = server.HotspotServer(("127.0.0.1", 0), server.HotspotHandler, stop_event)
                thread = threading.Thread(
                    target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True
                )
                thread.start()
                try:
                    port = httpd.server_address[1]
                    body = json.dumps(
                        {
                            "title": "图书馆自习",
                            "date": "2026-12-30",
                            "time": "14:00-15:30",
                            "place": "图书馆",
                            "note": "带书",
                        }
                    ).encode("utf-8")
                    req = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/events",
                        data=body,
                        method="POST",
                        headers={"Content-Type": "application/json"},
                    )
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        payload = json.loads(resp.read().decode("utf-8"))
                    self.assertTrue(payload["ok"])
                    event = payload["event"]
                    self.assertEqual(event["title"], "图书馆自习")
                    self.assertEqual(event["date"], "2026-12-30")
                    self.assertEqual(event["start"], "14:00")
                    self.assertEqual(event["end"], "15:30")
                    self.assertEqual(event["place"], "图书馆")
                    saved = json.loads(cal_path.read_text(encoding="utf-8"))
                    self.assertEqual(len(saved["events"]), 1)
                    self.assertEqual(saved["events"][0]["id"], event["id"])

                    bad = urllib.request.Request(
                        f"http://127.0.0.1:{port}/api/events",
                        data=json.dumps({"title": "", "date": "2026-12-30", "time": "14:00"}).encode("utf-8"),
                        method="POST",
                        headers={"Content-Type": "application/json"},
                    )
                    with self.assertRaises(urllib.error.HTTPError) as err:
                        urllib.request.urlopen(bad, timeout=5)
                    self.assertEqual(err.exception.code, 400)
                finally:
                    stop_event.set()
                    httpd.shutdown()
                    httpd.server_close()
                    thread.join(timeout=3)

    def test_sse_sends_hello(self) -> None:
        stop_event = threading.Event()
        httpd = server.HotspotServer(("127.0.0.1", 0), server.HotspotHandler, stop_event)
        thread = threading.Thread(target=httpd.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        thread.start()
        try:
            port = httpd.server_address[1]
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/stream", timeout=5) as resp:
                self.assertTrue(resp.headers["Content-Type"].startswith("text/event-stream"))
                first = resp.readline().decode("utf-8")
                second = resp.readline().decode("utf-8")
                third = resp.readline().decode("utf-8")
            self.assertIn("retry:", first)
            self.assertIn("event: hello", second + third)
        finally:
            stop_event.set()
            httpd.shutdown()
            httpd.server_close()
            thread.join(timeout=3)


if __name__ == "__main__":
    unittest.main()
