"""热点日程服务.

电脑加入手机热点后, 在局域网里提供:
  GET /              手机端实时日程页 (PWA)
  GET /api/state     未来 N 天日程 JSON
  GET /api/stream    SSE 推送, calendar.json 一变就通知手机
  GET /feed.ics      实时生成的 iCalendar (热点 ICS 订阅)
  GET /health        健康检查
  POST /api/events/{id} 更新日程; DELETE /api/events/{id} 删除日程 (同时同步 Radicale)
  POST /api/agent/chat   JSON {"text": ...} 交电脑端 DeepSeek Agent 直接增删改日程
  POST /api/agent/voice  raw WAV -> 电脑端语音识别 (DeepSeek /v1/tools/asr) -> DeepSeek Agent

同时通过 mDNS 广播 camp.local, 热点 IP 变化时手机仍可用
http://camp.local:8766/ 访问 (需浏览器支持 .local 解析).
"""

from __future__ import annotations

import json
import re
import socket
import struct
import threading
import time
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

from camp.data import agenda, semester
from camp.output import exporter, ical

STATIC_DIR = Path(__file__).resolve().parent / "static"
DEFAULT_HOSTNAME = "camp.local"
DEFAULT_PORT = 8766
DISCOVERY_PORT = 8767
DISCOVERY_MESSAGE = b"CAMP_DISCOVER"
MDNS_ADDRESS = "224.0.0.251"
MDNS_PORT = 5353
WEEKDAY_NAMES = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]
_DATA_LOCK = threading.RLock()


class EventOpError(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.message = message


def _parse_event_path(path: str) -> int | None:
    match = re.fullmatch(r"/api/events/([^/]+)", path)
    if not match:
        return None
    try:
        return int(match.group(1))
    except ValueError:
        return None


def _save_and_sync(data: dict) -> None:
    agenda.save(data)
    exporter.export_radicale_calendar(data, date.today(), 60)


def update_event(event_id: int, payload: dict) -> tuple[dict, list[str]]:
    """按字段更新一条日程, 并同步到 Radicale."""
    if not isinstance(payload, dict):
        raise EventOpError(400, "body must be a JSON object")
    with _DATA_LOCK:
        data = agenda.load()
        event = agenda.find_event(data, event_id)
        if not event:
            raise EventOpError(404, f"event {event_id} not found")
        changed: list[str] = []
        if "title" in payload:
            title = str(payload.get("title") or "").strip()
            if not title:
                raise EventOpError(400, "title cannot be empty")
            event["title"] = title
            changed.append("title")
        if "time" in payload and payload.get("time") is not None:
            start, end = agenda.parse_time(str(payload["time"]))
            if not start:
                raise EventOpError(400, "time cannot be empty")
            event["start"] = start
            event["end"] = end
            changed.append("time")
        elif "start" in payload or "end" in payload:
            if "start" in payload:
                event["start"] = str(payload.get("start") or "").strip()
            if "end" in payload:
                event["end"] = str(payload.get("end") or "").strip()
            changed.append("time")
        for key in ("place", "teacher", "note"):
            if key in payload:
                event[key] = str(payload.get(key) or "").strip()
                changed.append(key)
        if "date" in payload and payload.get("date") is not None:
            value = str(payload.get("date") or "").strip()
            if value:
                try:
                    datetime.strptime(value, "%Y-%m-%d")
                except ValueError:
                    raise EventOpError(400, "date format should be YYYY-MM-DD")
                event["date"] = value
                event.pop("weekday", None)
                event.pop("weeks", None)
            else:
                event.pop("date", None)
            changed.append("date")
        if not changed:
            return event, []
        _save_and_sync(data)
        return event, changed


def delete_event(event_id: int) -> dict:
    """删除一条日程, 并同步到 Radicale."""
    with _DATA_LOCK:
        data = agenda.load()
        event = agenda.find_event(data, event_id)
        if not event:
            raise EventOpError(404, f"event {event_id} not found")
        agenda.remove_event(data, event_id)
        _save_and_sync(data)
        return event


def primary_ip() -> str:
    """当前默认出口网卡的 IPv4, 热点下就是电脑在热点里的地址."""
    for target in (("10.255.255.255", 1), ("8.8.8.8", 80)):
        try:
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
                sock.connect(target)
                ip = sock.getsockname()[0]
                if ip and not ip.startswith("127."):
                    return ip
        except OSError:
            continue
    return "127.0.0.1"


def state_version() -> str:
    """日程或学期配置或日期变化时返回不同的版本串."""
    parts = [date.today().isoformat()]
    for path in (agenda.PATH, semester.PATH):
        try:
            stat = path.stat()
            parts.append(f"{path.name}:{stat.st_mtime_ns}:{stat.st_size}")
        except OSError:
            parts.append(f"{path.name}:0")
    return "|".join(parts)


def build_state(
    days: int = 30,
    today: date | None = None,
    data: dict | None = None,
    now: datetime | None = None,
) -> dict:
    """组装手机端渲染需要的日程 JSON."""
    now = now or datetime.now().astimezone()
    today = today or now.date()
    days = max(1, min(int(days), 60))
    data = data if data is not None else agenda.load()
    week = agenda.week_number(data, today)
    current_semester = semester.current()
    items = []
    for offset in range(days):
        day = today + timedelta(days=offset)
        events = []
        for event in agenda.events_on(data, day):
            events.append(
                {
                    "id": event.get("id"),
                    "title": event.get("title") or "",
                    "start": event.get("start") or "",
                    "end": event.get("end") or "",
                    "place": event.get("place") or "",
                    "teacher": event.get("teacher") or "",
                    "extra": event.get("extra") or "",
                    "note": event.get("note") or "",
                    "kind": event.get("kind") or "event",
                }
            )
        items.append(
            {
                "date": day.isoformat(),
                "month": day.month,
                "day": day.day,
                "weekday": WEEKDAY_NAMES[day.weekday()],
                "is_today": offset == 0,
                "week": agenda.week_number(data, day),
                "events": events,
            }
        )
    return {
        "ok": True,
        "now": now.isoformat(timespec="seconds"),
        "today": today.isoformat(),
        "weekday": WEEKDAY_NAMES[today.weekday()],
        "week": week,
        "semester": current_semester.get("name") or current_semester.get("id") or "",
        "version": state_version(),
        "days": items,
    }


def _encode_name(name: str) -> bytes:
    out = b""
    for label in name.strip(".").split("."):
        raw = label.encode("ascii", "ignore")
        out += bytes([len(raw)]) + raw
    return out + b"\x00"


def _question_end(data: bytes) -> int | None:
    """返回第一个 question 结束位置, 解析失败返回 None."""
    if len(data) < 12:
        return None
    idx = 12
    while idx < len(data):
        length = data[idx]
        idx += 1
        if length == 0:
            break
        if length & 0xC0:
            idx += 1
            break
        idx += length
    else:
        return None
    if idx + 4 > len(data):
        return None
    return idx + 4


def _first_question(data: bytes) -> tuple[str, int] | None:
    if len(data) < 12:
        return None
    qdcount = struct.unpack("!H", data[4:6])[0]
    if qdcount < 1:
        return None
    idx = 12
    labels: list[str] = []
    while idx < len(data):
        length = data[idx]
        idx += 1
        if length == 0:
            break
        if length & 0xC0:
            idx += 1
            break
        labels.append(data[idx : idx + length].decode("ascii", "ignore"))
        idx += length
    else:
        return None
    if idx + 4 > len(data):
        return None
    qtype = struct.unpack("!H", data[idx : idx + 2])[0]
    return ".".join(labels).lower(), qtype


def build_mdns_response(query: bytes, hostname: str, ip: str) -> bytes | None:
    """对 camp.local 的 A/ANY 查询返回 mDNS 响应, 其他查询忽略."""
    first = _first_question(query)
    if not first:
        return None
    qname, qtype = first
    if qname.rstrip(".") != hostname.lower().rstrip(".") or qtype not in (1, 255):
        return None
    qend = _question_end(query)
    if not qend:
        return None
    transaction_id = struct.unpack("!H", query[0:2])[0]
    header = struct.pack("!HHHHHH", transaction_id, 0x8400, 1, 1, 0, 0)
    question_bytes = query[12:qend]
    # 名字用指针指回 question, cache-flush 位打开
    answer = b"\xc0\x0c" + struct.pack("!HHIH", 1, 0x8001, 120, 4) + socket.inet_aton(ip)
    return header + question_bytes + answer


class MDNSResponder(threading.Thread):
    """极简 mDNS 响应器: 只回答 camp.local 的 A 记录."""

    def __init__(
        self,
        hostname: str = DEFAULT_HOSTNAME,
        get_ip=primary_ip,
        stop_event: threading.Event | None = None,
    ) -> None:
        super().__init__(daemon=True, name="camp-mdns")
        self.hostname = hostname
        self.get_ip = get_ip
        self.stop_event = stop_event or threading.Event()
        self.ready = threading.Event()
        self.error: str | None = None

    def _open_socket(self, ip: str) -> socket.socket:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("", MDNS_PORT))
        mreq = socket.inet_aton(MDNS_ADDRESS) + socket.inet_aton(ip)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_ADD_MEMBERSHIP, mreq)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 1)
        try:
            sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(ip))
        except OSError:
            pass
        sock.settimeout(1.0)
        return sock

    def _announce(self, sock: socket.socket, ip: str) -> None:
        packet = (
            struct.pack("!HHHHHH", 0, 0x8400, 0, 1, 0, 0)
            + _encode_name(self.hostname)
            + struct.pack("!HHIH", 1, 0x8001, 120, 4)
            + socket.inet_aton(ip)
        )
        try:
            sock.sendto(packet, (MDNS_ADDRESS, MDNS_PORT))
        except OSError:
            pass

    def run(self) -> None:
        ip = ""
        sock: socket.socket | None = None
        last_announce = 0.0
        while not self.stop_event.is_set():
            current_ip = self.get_ip()
            if current_ip != ip:
                if sock is not None:
                    sock.close()
                    sock = None
                try:
                    sock = self._open_socket(current_ip)
                    ip = current_ip
                    self.error = None
                    self.ready.set()
                    self._announce(sock, ip)
                    last_announce = time.monotonic()
                except OSError as exc:
                    self.error = str(exc)
                    ip = ""
                    self.stop_event.wait(3.0)
                    continue
            try:
                data, addr = sock.recvfrom(2048)
            except socket.timeout:
                data = None
            except OSError:
                sock = None
                continue
            if data is not None:
                response = build_mdns_response(data, self.hostname, ip)
                if response:
                    # 同时单播回查询方和多播广播, 兼容 Windows 与 Android 的不同解析器.
                    for target in (addr, (MDNS_ADDRESS, MDNS_PORT)):
                        try:
                            sock.sendto(response, target)
                        except OSError:
                            pass
            if time.monotonic() - last_announce >= 20:
                self._announce(sock, ip)
                last_announce = time.monotonic()
        if sock is not None:
            sock.close()


def discovery_reply(data: bytes, ip: str, port: int) -> bytes | None:
    """UDP 发现请求的应答报文."""
    if data.strip() != DISCOVERY_MESSAGE:
        return None
    payload = {"ok": True, "ip": ip, "port": port, "name": "camp"}
    return json.dumps(payload, ensure_ascii=False).encode("utf-8")


class UDPDiscoveryResponder(threading.Thread):
    """回答手机 App 的 UDP 广播发现请求, 解决热点 IP 变化和 .local 不可解析问题."""

    def __init__(
        self,
        http_port: int = DEFAULT_PORT,
        port: int = DISCOVERY_PORT,
        get_ip=primary_ip,
        stop_event: threading.Event | None = None,
    ) -> None:
        super().__init__(daemon=True, name="camp-discovery")
        self.http_port = http_port
        self.port = port
        self.get_ip = get_ip
        self.stop_event = stop_event or threading.Event()
        self.error: str | None = None

    def run(self) -> None:
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM, socket.IPPROTO_UDP)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            sock.bind(("0.0.0.0", self.port))
            sock.settimeout(1.0)
        except OSError as exc:
            self.error = str(exc)
            sock.close()
            return
        try:
            while not self.stop_event.is_set():
                try:
                    data, addr = sock.recvfrom(512)
                except socket.timeout:
                    continue
                except OSError:
                    break
                reply = discovery_reply(data, self.get_ip(), self.http_port)
                if reply:
                    try:
                        sock.sendto(reply, addr)
                    except OSError:
                        pass
        finally:
            sock.close()


class HotspotServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(self, address, handler, stop_event: threading.Event) -> None:
        super().__init__(address, handler)
        self.stop_event = stop_event


class HotspotHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "camp-hotspot/1.0"

    def log_message(self, format: str, *args) -> None:  # noqa: A002
        print(f"[http] {self.client_address[0]} {format % args}", flush=True)

    def _send_bytes(self, status: int, body: bytes, content_type: str) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
        self.close_connection = True

    def _send_json(self, payload: dict, status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self._send_bytes(status, body, "application/json; charset=utf-8")

    def _read_raw(self, limit: int) -> bytes:
        try:
            length = int(self.headers.get("Content-Length") or "0")
        except ValueError:
            length = 0
        if length <= 0 or length > limit:
            raise EventOpError(400, "invalid body")
        return self.rfile.read(length)

    def _read_json(self) -> dict:
        raw = self._read_raw(1_000_000)
        try:
            return json.loads(raw.decode("utf-8"))
        except Exception:
            raise EventOpError(400, "invalid json")

    def _send_file(self, name: str, content_type: str) -> None:
        path = STATIC_DIR / name
        if not path.is_file():
            self._send_json({"ok": False, "error": "not found"}, 404)
            return
        self._send_bytes(200, path.read_bytes(), content_type)

    def _stream(self) -> None:
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache, no-transform")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self.end_headers()

        def write_chunk(text: str) -> None:
            self.wfile.write(text.encode("utf-8"))
            self.wfile.flush()

        try:
            write_chunk("retry: 2000\n\n")
            last_version = state_version()
            hello = json.dumps({"version": last_version}, ensure_ascii=False)
            write_chunk(f"event: hello\ndata: {hello}\n\n")
            last_ping = time.monotonic()
            while not self.server.stop_event.is_set():
                time.sleep(0.4)
                current = state_version()
                if current != last_version:
                    last_version = current
                    payload = json.dumps(
                        {"version": current, "at": datetime.now().strftime("%H:%M:%S")},
                        ensure_ascii=False,
                    )
                    write_chunk(f"event: update\ndata: {payload}\n\n")
                    last_ping = time.monotonic()
                elif time.monotonic() - last_ping >= 15:
                    write_chunk(": ping\n\n")
                    last_ping = time.monotonic()
        except (BrokenPipeError, ConnectionAbortedError, ConnectionResetError, OSError):
            return
        self.close_connection = True

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        if path in ("/", "/index.html"):
            self._send_file("index.html", "text/html; charset=utf-8")
            return
        if path == "/manifest.webmanifest":
            self._send_file("manifest.webmanifest", "application/manifest+json; charset=utf-8")
            return
        if path in ("/icon-192.png", "/icon-512.png"):
            self._send_file(path.lstrip("/"), "image/png")
            return
        if path == "/api/state":
            query = parse_qs(parsed.query)
            try:
                days = int((query.get("days") or ["30"])[0])
            except ValueError:
                days = 30
            self._send_json(build_state(days=days))
            return
        if path == "/api/stream":
            self._stream()
            return
        if path == "/feed.ics":
            query = parse_qs(parsed.query)
            try:
                feed_days = int((query.get("days") or ["30"])[0])
            except ValueError:
                feed_days = 30
            feed_days = max(1, min(feed_days, 60))
            text = ical.render_ics(agenda.load(), date.today(), feed_days, title="校园日程")
            self._send_bytes(200, text.encode("utf-8"), "text/calendar; charset=utf-8")
            return
        if path == "/health":
            self._send_json({"ok": True, "ip": primary_ip(), "version": state_version()})
            return
        self._send_json({"ok": False, "error": "not found"}, 404)

    def _handle_update(self, event_id: int) -> None:
        try:
            payload = self._read_json()
            event, changed = update_event(event_id, payload)
            self._send_json(
                {
                    "ok": True,
                    "event": event,
                    "changed": changed,
                    "version": state_version(),
                }
            )
        except EventOpError as exc:
            self._send_json({"ok": False, "error": exc.message}, exc.status)
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, 500)

    def do_PATCH(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        event_id = _parse_event_path(parsed.path)
        if event_id is None:
            self._send_json({"ok": False, "error": "not found"}, 404)
            return
        self._handle_update(event_id)

    def _handle_agent_voice(self) -> None:
        from camp.hotspot import agent

        try:
            raw = self._read_raw(agent.MAX_AUDIO_BYTES)
            self._send_json(agent.handle_voice(raw))
        except (EventOpError, agent.AgentError) as exc:
            self._send_json({"ok": False, "error": str(exc)}, 400)
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, 500)

    def _handle_agent_chat(self) -> None:
        from camp.hotspot import agent

        try:
            payload = self._read_json()
            self._send_json(agent.handle_chat(payload))
        except (EventOpError, agent.AgentError) as exc:
            self._send_json({"ok": False, "error": str(exc)}, 400)
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, 500)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        if path == "/api/agent/voice":
            self._handle_agent_voice()
            return
        if path == "/api/agent/chat":
            self._handle_agent_chat()
            return
        # Android HttpURLConnection 不支持 PATCH, 允许 POST /api/events/{id} 更新.
        event_id = _parse_event_path(path)
        if event_id is None:
            self._send_json({"ok": False, "error": "not found"}, 404)
            return
        self._handle_update(event_id)

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        event_id = _parse_event_path(parsed.path)
        if event_id is None:
            self._send_json({"ok": False, "error": "not found"}, 404)
            return
        try:
            event = delete_event(event_id)
            self._send_json({"ok": True, "deleted": event, "version": state_version()})
        except EventOpError as exc:
            self._send_json({"ok": False, "error": exc.message}, exc.status)
        except Exception as exc:
            self._send_json({"ok": False, "error": str(exc)}, 500)


def serve(
    host: str = "0.0.0.0",
    port: int = DEFAULT_PORT,
    enable_mdns: bool = True,
    hostname: str = DEFAULT_HOSTNAME,
    stop_event: threading.Event | None = None,
) -> None:
    stop_event = stop_event or threading.Event()
    httpd = HotspotServer((host, port), HotspotHandler, stop_event)
    responder = None
    if enable_mdns:
        responder = MDNSResponder(hostname=hostname, stop_event=stop_event)
        responder.start()
        responder.ready.wait(1.5)
        if responder.error:
            print(f"[mdns] unavailable: {responder.error}", flush=True)
    discovery = UDPDiscoveryResponder(http_port=port, stop_event=stop_event)
    discovery.start()
    time.sleep(0.1)
    if discovery.error:
        print(f"[discovery] unavailable: {discovery.error}", flush=True)
    try:
        httpd.serve_forever(poll_interval=0.5)
    except KeyboardInterrupt:
        pass
    finally:
        stop_event.set()
        httpd.server_close()
