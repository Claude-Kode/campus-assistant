"""电脑端语音识别 / AI 日程 Agent 基础测试."""

from __future__ import annotations

import unittest
from unittest.mock import patch

from camp.hotspot import agent


class AgentTests(unittest.TestCase):
    def test_strip_tags(self) -> None:
        self.assertEqual(agent._strip_tags("<|zh|>明天下午三点开会<|end|>"), "明天下午三点开会")

    def test_transcribe_rejects_short_audio(self) -> None:
        with patch.dict("os.environ", {"DEEPSEEK_API_KEY": "test-key"}):
            with self.assertRaises(agent.AgentError) as ctx:
                agent.transcribe_wav(b"RIFF" + b"\x00" * 100)
        self.assertIn("录音太短", str(ctx.exception))

    def test_transcribe_requires_api_key(self) -> None:
        with patch.dict("os.environ", {"DEEPSEEK_API_KEY": ""}, clear=False):
            with self.assertRaises(agent.AgentError) as ctx:
                agent.transcribe_wav(b"\x00" * 4000)
        self.assertIn("DEEPSEEK_API_KEY", str(ctx.exception))

    def test_execute_unknown_tool(self) -> None:
        result = agent.execute_tool("nope", {})
        self.assertFalse(result["ok"])
        self.assertIn("未知工具", result["error"])

    def test_execute_list_events(self) -> None:
        result = agent.execute_tool("list_events", {"days": 7})
        self.assertTrue(result["ok"])
        self.assertIsInstance(result["events"], list)

    def test_add_event_validates_date(self) -> None:
        result = agent.execute_tool(
            "add_event", {"title": "测试", "date": "2026/12/29", "start": "10:00"}
        )
        self.assertFalse(result["ok"])
        self.assertIn("YYYY-MM-DD", result["error"])

    def test_events_context_format(self) -> None:
        calls = []

        def fake_events(days: int = 14):
            calls.append(days)
            return [
                {
                    "id": 7,
                    "date": "2026-12-29",
                    "weekday": "周二",
                    "start": "10:00",
                    "end": "11:40",
                    "title": "睡觉",
                    "place": "宿舍",
                    "note": "",
                    "kind": "event",
                }
            ]

        with patch.object(agent, "_event_lines", side_effect=fake_events):
            text = agent._events_context(7)
        self.assertEqual(calls, [7])
        self.assertIn("#7 2026-12-29 周二 10:00-11:40 睡觉", text)
        self.assertIn("地点:宿舍", text)


if __name__ == "__main__":
    unittest.main()
