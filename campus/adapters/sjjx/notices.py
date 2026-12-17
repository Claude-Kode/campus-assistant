"""实践教学系统: 调停课通知.

这个系统是实验排课用的, 没有作业功能. 有用的是首页那张
"调停课通知(N)" 表格: 哪门课的第几周调到了第几周.

页面: /teachn/teachnAction/index.action
表格: table#stop
"""

from __future__ import annotations

import html as html_mod
import re
from datetime import datetime

import httpx

from campus.adapters.sjjx import cas, session

INDEX = "/teachn/teachnAction/index.action"
_ROW = re.compile(
    r"<tr>\s*<td>\s*(\d+)\s*</td>\s*<td>(.*?)</td>\s*<td>\s*([\d\-: ]+?)\s*</td>\s*</tr>",
    re.S,
)


class NeedsLogin(RuntimeError):
    """实践教学系统登录态失效."""


def _client() -> httpx.Client:
    client = session.load_client()
    if client is not None:
        return client
    try:
        client, _ = cas.login_via_cas()
    except cas.CasError as exc:
        raise NeedsLogin(f"CAS 换票失败: {exc}") from exc
    if not session.is_logged_in(client):
        raise NeedsLogin("CAS 换票后仍未登录, 需要重新扫码 aTrust")
    session.save_cookies(client)
    return client


def fetch() -> list[dict]:
    client = _client()
    resp = client.get(INDEX)
    if resp.status_code != 200:
        raise NeedsLogin(f"实践教学首页返回 HTTP {resp.status_code}")
    html = resp.text
    if session._LOGIN_REDIRECT in html:
        raise NeedsLogin("实践教学会话失效, 需要重新扫码 aTrust")

    rows: list[dict] = []
    for notice_id, content, posted in _ROW.findall(html):
        text = html_mod.unescape(re.sub(r"<[^>]+>", "", content))
        text = " ".join(text.split())
        rows.append(
            {
                "id": notice_id,
                "content": text,
                "course": _course_name(text),
                "posted": posted,
            }
        )
    return rows


def _course_name(text: str) -> str:
    match = re.search(r"课程[:：]\s*([^,，]+)", text)
    return match.group(1).strip() if match else ""


def format_compact(rows: list[dict]) -> str:
    if not rows:
        return "没有调停课通知"
    lines = [f"调停课通知 {len(rows)} 条"]
    for row in rows:
        lines.append(f"{row['posted'][:10]}  {row['course']}")
        lines.append(f"    {row['content']}")
    return "\n".join(lines)


def dump(rows: list[dict], path) -> None:
    import json

    payload = {
        "fetched_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        "items": rows,
    }
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
