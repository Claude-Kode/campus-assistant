"""电脑端语音识别 + AI 日程 Agent.

手机只负责录音并 POST 原始 WAV 到 /api/agent/voice.
本模块在电脑上完成:
  1. DeepSeek 语音识别 (与 OpenCode voice-input 相同的 /v1/tools/asr)
  2. DeepSeek 工具调用, 直接增删改本地日程 (删除不做二次确认)
  3. 返回一句中文确认文本, 同时历史 SSE 会通知手机刷新小组件
"""

from __future__ import annotations

import json
import os
import re
from datetime import date, datetime, timedelta

import httpx

from camp.hotspot.server import WEEKDAY_NAMES

ASR_ENDPOINT = os.environ.get("DEEPSEEK_ASR_ENDPOINT", "https://api.deepseek.com/v1/tools/asr")
CHAT_ENDPOINT = os.environ.get("DEEPSEEK_CHAT_ENDPOINT", "https://api.deepseek.com/chat/completions")
CHAT_MODEL = os.environ.get("CAMP_AGENT_MODEL", "deepseek-flash")
MAX_AUDIO_BYTES = 8 * 1024 * 1024


class AgentError(Exception):
    pass


def _api_key() -> str:
    key = os.environ.get("DEEPSEEK_API_KEY", "").strip()
    if not key:
        raise AgentError("电脑端未设置 DEEPSEEK_API_KEY")
    return key


def _strip_tags(text: str) -> str:
    return re.sub(r"<\|[^|>]*\|>", "", text or "").strip()


def transcribe_wav(raw: bytes) -> str:
    """调用 DeepSeek 语音识别, 返回纯文本."""
    key = _api_key()
    if len(raw) < 1500:
        raise AgentError("录音太短")
    if len(raw) > MAX_AUDIO_BYTES:
        raise AgentError("录音文件过大")
    try:
        response = httpx.post(
            ASR_ENDPOINT,
            headers={"Authorization": f"Bearer {key}"},
            files={"file": ("audio.wav", raw, "audio/wav")},
            timeout=60.0,
        )
    except httpx.HTTPError as exc:
        raise AgentError(f"语音识别服务连接失败: {exc}")
    if response.status_code != 200:
        raise AgentError(f"语音识别失败 (HTTP {response.status_code}): {response.text[:160]}")
    try:
        data = response.json()
    except Exception:
        text = response.text
    else:
        text = data.get("text") if isinstance(data, dict) else str(data)
    text = _strip_tags(str(text or ""))
    if not text:
        raise AgentError("没听清, 请再说一次")
    return text


def _event_lines(days: int = 14) -> list[dict]:
    from camp.data import agenda

    data = agenda.load()
    today = date.today()
    rows: list[dict] = []
    for offset in range(max(1, min(int(days), 60))):
        day = today + timedelta(days=offset)
        for event in agenda.events_on(data, day):
            rows.append(
                {
                    "id": event.get("id"),
                    "date": day.isoformat(),
                    "weekday": WEEKDAY_NAMES[day.weekday()],
                    "start": event.get("start") or "",
                    "end": event.get("end") or "",
                    "title": event.get("title") or "",
                    "place": event.get("place") or "",
                    "note": event.get("note") or "",
                    "kind": event.get("kind") or "event",
                }
            )
    return rows


def _events_context(days: int = 14) -> str:
    rows = _event_lines(days)
    if not rows:
        return "(未来 %d 天没有日程)" % days
    lines = []
    for row in rows:
        span = row["start"]
        if row["end"]:
            span = f"{row['start']}-{row['end']}"
        line = f"#{row['id']} {row['date']} {row['weekday']} {span} {row['title']}"
        if row["place"]:
            line += f" | 地点:{row['place']}"
        if row["note"]:
            line += f" | 备注:{row['note']}"
        lines.append(line)
    return "\n".join(lines)


def _add_event(payload: dict) -> dict:
    from camp.data import agenda
    from camp.hotspot import server as hs

    title = str(payload.get("title") or "").strip()
    if not title:
        raise AgentError("标题不能为空")
    date_text = str(payload.get("date") or "").strip()
    try:
        datetime.strptime(date_text, "%Y-%m-%d")
    except ValueError:
        raise AgentError("日期格式应为 YYYY-MM-DD")
    start = str(payload.get("start") or "").strip() or None
    end = str(payload.get("end") or "").strip() or None
    if payload.get("time"):
        start, end = agenda.parse_time(str(payload["time"]))
    if not start:
        raise AgentError("添加日程需要 start 时间 HH:MM")
    with hs._DATA_LOCK:
        data = agenda.load()
        event = agenda.add_event(
            data,
            title=title,
            kind="event",
            date=date_text,
            start=start,
            end=end,
            place=str(payload.get("place") or "").strip(),
            note=str(payload.get("note") or "").strip(),
            source="manual",
        )
        hs._save_and_sync(data)
        return event


TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "list_events",
            "description": "查看未来 N 天的日程列表, 返回事件 id, 日期, 时间和标题",
            "parameters": {
                "type": "object",
                "properties": {
                    "days": {"type": "integer", "description": "未来天数, 默认 14, 最大 60"}
                },
                "required": [],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "add_event",
            "description": "添加一条一次性日程",
            "parameters": {
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "日程标题"},
                    "date": {"type": "string", "description": "日期 YYYY-MM-DD"},
                    "start": {"type": "string", "description": "开始时间 HH:MM"},
                    "end": {"type": "string", "description": "结束时间 HH:MM, 可选"},
                    "place": {"type": "string", "description": "地点, 可选"},
                    "note": {"type": "string", "description": "备注, 可选"},
                },
                "required": ["title", "date", "start"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "update_event",
            "description": "修改一条已有日程, 只需传要改的字段",
            "parameters": {
                "type": "object",
                "properties": {
                    "id": {"type": "integer", "description": "日程 id"},
                    "title": {"type": "string"},
                    "date": {"type": "string", "description": "YYYY-MM-DD"},
                    "start": {"type": "string", "description": "HH:MM"},
                    "end": {"type": "string", "description": "HH:MM"},
                    "place": {"type": "string"},
                    "note": {"type": "string"},
                },
                "required": ["id"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "delete_event",
            "description": "删除一条日程; 用户明确说要删除时直接调用, 不要再次向用户确认",
            "parameters": {
                "type": "object",
                "properties": {"id": {"type": "integer", "description": "要删除的日程 id"}},
                "required": ["id"],
            },
        },
    },
]


def execute_tool(name: str, args: dict) -> dict:
    from camp.hotspot import server as hs

    try:
        if name == "list_events":
            days = int(args.get("days") or 14)
            return {"ok": True, "events": _event_lines(days)}
        if name == "add_event":
            event = _add_event(args)
            return {"ok": True, "event": event}
        if name == "update_event":
            event_id = int(args.pop("id"))
            event, changed = hs.update_event(event_id, args)
            return {"ok": True, "event": event, "changed": changed}
        if name == "delete_event":
            event_id = int(args.get("id"))
            event = hs.delete_event(event_id)
            return {"ok": True, "deleted": event}
        return {"ok": False, "error": f"未知工具: {name}"}
    except hs.EventOpError as exc:
        return {"ok": False, "error": exc.message}
    except Exception as exc:
        return {"ok": False, "error": str(exc)}


def _system_prompt() -> str:
    from camp.data import agenda

    now = datetime.now().astimezone()
    today = now.date()
    week = agenda.week_number(agenda.load(), today)
    week_text = f"第 {week} 周" if week else "非学期周"
    return (
        "你是运行在用户电脑上的中文日程管理助手, 通过工具直接操作日程数据.\n"
        f"当前时间: {now:%Y-%m-%d %H:%M} {WEEKDAY_NAMES[today.weekday()]} ({week_text})\n"
        f"当前日历 (未来 14 天):\n{_events_context(14)}\n"
        "规则:\n"
        "1. 用户说的时间都是 Asia/Shanghai 本地时间, 相对日期 (今天/明天/后天/下周X) 以当前时间为基准换算成 YYYY-MM-DD.\n"
        "2. 修改或删除时, 从上面的列表里选择最匹配的 id; 匹配多个时选标题+日期+时间最接近的那个.\n"
        "3. 用户明确要求删除时, 直接调用 delete_event, 不要再追问或要求确认.\n"
        "4. 添加一次性日程必须调用 add_event, 至少给出 title, date, start; 尽量解析 end/place/note.\n"
        "5. 操作成功后用一句简短中文确认 (包含日期/时间/标题); 失败时说明原因.\n"
        "6. 不要编造 id, 不要输出冗长解释."
    )


def chat(text: str) -> dict:
    """单轮自然语言 -> DeepSeek 工具调用 -> 直接修改日程 -> 确认文本."""
    key = _api_key()
    text = str(text or "").strip()
    if not text:
        raise AgentError("内容为空")
    messages: list[dict] = [
        {"role": "system", "content": _system_prompt()},
        {"role": "user", "content": text},
    ]
    actions: list[dict] = []
    reply = ""
    for _ in range(5):
        body = {
            "model": CHAT_MODEL,
            "messages": messages,
            "tools": TOOLS,
            "tool_choice": "auto",
            "temperature": 0.1,
        }
        try:
            response = httpx.post(
                CHAT_ENDPOINT,
                headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
                json=body,
                timeout=60.0,
            )
        except httpx.HTTPError as exc:
            raise AgentError(f"AI 服务连接失败: {exc}")
        if response.status_code != 200:
            raise AgentError(f"AI 服务失败 (HTTP {response.status_code}): {response.text[:160]}")
        try:
            payload = response.json()
            message = payload["choices"][0]["message"]
        except Exception:
            raise AgentError("AI 返回格式异常")
        tool_calls = message.get("tool_calls") or []
        if not tool_calls:
            reply = str(message.get("content") or "").strip()
            break
        messages.append(
            {
                "role": "assistant",
                "content": message.get("content") or "",
                "tool_calls": tool_calls,
            }
        )
        for call in tool_calls:
            function = call.get("function") or {}
            name = str(function.get("name") or "")
            raw_args = function.get("arguments") or "{}"
            try:
                args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                if not isinstance(args, dict):
                    args = {}
            except Exception:
                args = {}
                result = {"ok": False, "error": "参数不是合法 JSON"}
            else:
                args = dict(args)
                result = execute_tool(name, args)
            actions.append({"tool": name, "args": args, "ok": bool(result.get("ok"))})
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": call.get("id") or "",
                    "content": json.dumps(result, ensure_ascii=False),
                }
            )
    if not reply:
        reply = "已完成" if any(a["ok"] for a in actions) else "没有执行任何操作"
    from camp.hotspot import server as hs

    return {
        "ok": True,
        "text": text,
        "reply": reply,
        "actions": actions,
        "version": hs.state_version(),
    }


def handle_voice(raw: bytes) -> dict:
    transcript = transcribe_wav(raw)
    result = chat(transcript)
    result["transcript"] = transcript
    result["text"] = transcript
    return result


def handle_chat(payload: dict) -> dict:
    if not isinstance(payload, dict):
        raise AgentError("请求体必须是 JSON 对象")
    return chat(str(payload.get("text") or ""))
