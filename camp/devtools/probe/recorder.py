"""抓包记录器.

职责边界极窄: 把 XHR/fetch 响应原样写到磁盘, 附一份元数据索引.
不做解析, 不做去重, 不做判断 - 验证阶段宁可多存, 不可漏存.
"""

from __future__ import annotations

import json
import re
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

from playwright.sync_api import Page, Response

# 敏感头不落盘. 需要复放时从 .auth/<平台>/state.json 里取 cookie.
_REDACT = {"cookie", "set-cookie", "authorization", "x-token", "token"}

_EXT_BY_TYPE = {
    "application/json": ".json",
    "text/json": ".json",
    "application/ld+json": ".json",
    "text/html": ".html",
    "application/xhtml+xml": ".html",
    "text/plain": ".txt",
    "application/javascript": ".js",
    "text/javascript": ".js",
    "application/xml": ".xml",
    "text/xml": ".xml",
}

_SAFE = re.compile(r"[^A-Za-z0-9._-]+")


def ext_for(content_type: str) -> str:
    ct = (content_type or "").split(";")[0].strip().lower()
    if ct in _EXT_BY_TYPE:
        return _EXT_BY_TYPE[ct]
    if "json" in ct:
        return ".json"
    if "html" in ct:
        return ".html"
    if ct.startswith("image/"):
        return ".img"
    return ".bin"


def slug_for(url: str, limit: int = 56) -> str:
    """从 URL 里取一段人类可读的文件名片段."""
    parsed = urlparse(url)
    tail = parsed.path.rstrip("/").rsplit("/", 1)[-1] or parsed.hostname or "root"
    tail = _SAFE.sub("_", tail).strip("_")
    return (tail or "root")[:limit]


def _clean_headers(headers: dict[str, str]) -> dict[str, str]:
    return {
        k: ("<redacted>" if k.lower() in _REDACT else v)
        for k, v in headers.items()
    }


@dataclass
class Recorder:
    out_dir: Path
    capture: set[str] = field(default_factory=lambda: {"xhr", "fetch"})
    only_json: bool = False
    max_bytes: int = 8 * 1024 * 1024

    _seq: int = 0
    _entries: list[dict[str, Any]] = field(default_factory=list)
    _seen: dict[tuple[str, str], int] = field(default_factory=dict)
    _started: float = field(default_factory=time.time)

    def __post_init__(self) -> None:
        self.out_dir.mkdir(parents=True, exist_ok=True)

    # ---- 挂载 ----

    def attach(self, page: Page) -> None:
        page.on("response", self._on_response)

    # ---- 记录 ----

    def _on_response(self, resp: Response) -> None:
        try:
            req = resp.request
            if req.resource_type not in self.capture:
                return
            if self.only_json:
                ct = (resp.headers.get("content-type") or "").lower()
                if "json" not in ct:
                    return
        except Exception:
            return

        # 302 / 204 / 跨进程响应拿不到 body, 但请求本身必须记录下来.
        # 登录失败这类问题, 恰恰要在"空 body 的那条 POST"里找答案.
        body = b""
        body_error: str | None = None
        try:
            body = resp.body()
        except Exception as exc:
            body_error = type(exc).__name__

        self._store(resp, body, body_error)

    def _store(self, resp: Response, body: bytes, body_error: str | None = None) -> None:
        req = resp.request
        url = req.url
        ctype = resp.headers.get("content-type") or ""
        key = (req.method, url)
        dup = self._seen.get(key, 0) + 1
        self._seen[key] = dup

        seq = self._seq
        self._seq += 1

        saved: str | None = None
        if body and len(body) <= self.max_bytes:
            name = f"{seq:04d}_{req.method}_{slug_for(url)}{ext_for(ctype)}"
            try:
                (self.out_dir / name).write_bytes(body)
                saved = name
            except OSError:
                saved = None

        self._entries.append(
            {
                "seq": seq,
                "ts": datetime.now().isoformat(timespec="milliseconds"),
                "method": req.method,
                "status": resp.status,
                "resource_type": req.resource_type,
                "url": url,
                "content_type": ctype,
                "bytes": len(body),
                "dup": dup,
                "file": saved,
                "body_error": body_error,
                "has_post_data": bool(req.post_data),
                "post_data": req.post_data,
                "req_headers": _clean_headers(req.headers),
            }
        )

        mark = "P" if req.post_data else " "
        note = f"  <body: {body_error}>" if body_error else ("" if body else "  <empty>")
        print(
            f"  {seq:04d}{mark} {resp.status} {req.method:<4} "
            f"{len(body):>8}B  {url[:110]}{note}",
            flush=True,
        )

    # ---- 手动快照 ----

    def snapshot(self, page: Page) -> Path | None:
        try:
            html = page.content()
            url = page.url
            title = page.title()
        except Exception:
            return None

        snap_dir = self.out_dir / "snapshots"
        snap_dir.mkdir(parents=True, exist_ok=True)
        idx = len(list(snap_dir.glob("*.html")))
        base = f"{idx:02d}_{slug_for(url)}"
        (snap_dir / f"{base}.html").write_text(html, encoding="utf-8")
        (snap_dir / f"{base}.json").write_text(
            json.dumps({"url": url, "title": title}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        return snap_dir / f"{base}.html"

    # ---- 收尾 ----

    def finalize(self, meta: dict[str, Any]) -> Path:
        lines = [json.dumps(e, ensure_ascii=False) for e in self._entries]
        (self.out_dir / "index.jsonl").write_text("\n".join(lines), encoding="utf-8")
        (self.out_dir / "index.json").write_text(
            json.dumps(self._entries, ensure_ascii=False, indent=2), encoding="utf-8"
        )

        summary = {
            **meta,
            "requests": len(self._entries),
            "json_requests": sum(
                1 for e in self._entries if "json" in (e["content_type"] or "").lower()
            ),
            "unique_urls": len(self._seen),
            "elapsed_sec": round(time.time() - self._started, 1),
            "ended_at": datetime.now().isoformat(timespec="seconds"),
        }
        (self.out_dir / "meta.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8"
        )
        return self.out_dir
