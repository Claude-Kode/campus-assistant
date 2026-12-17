"""U+ (EduPlus) 作业清单与提交.

平台: http://10.10.15.34
登录态: .auth/uplus/state.json (Playwright storage_state)

关键路由:
    课程页     /course/course/{courseId}/xiaou
    作业列表   /course/course/{courseId}/HomeworkPage
    做作业     /course/workAnswer/{courseId}/{publishedId}/true?...
"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path

import httpx

from campus import settings
from campus.config import AUTH_DIR

BASE = settings.url("uplus")
STATE = AUTH_DIR / "uplus" / "state.json"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/159.0.0.0 Safari/537.36"
)


class NeedsLogin(RuntimeError):
    """U+ 登录态失效."""


def _client() -> httpx.Client:
    if not STATE.exists():
        raise NeedsLogin(f"没有 U+ 登录态: {STATE}")
    data = json.loads(STATE.read_text(encoding="utf-8"))
    client = httpx.Client(
        base_url=BASE,
        timeout=20.0,
        follow_redirects=True,
        headers={"User-Agent": UA, "Accept": "application/json, text/plain, */*"},
    )
    for cookie in data.get("cookies", []):
        if cookie.get("value"):
            client.cookies.set(
                cookie["name"],
                cookie["value"],
                domain=cookie.get("domain") or "",
                path=cookie.get("path") or "/",
            )
    return client


def access_token(client: httpx.Client) -> str:
    resp = _get_with_retry(client, "/api/base/session/token")
    if resp.status_code != 200:
        raise NeedsLogin("U+ 会话失效, 先跑 campus uplus login")
    try:
        return resp.json()["data"]["identity"]["token"]["accessToken"]
    except Exception as exc:
        raise NeedsLogin("U+ token 解析失败, 先跑 campus uplus login") from exc


def courses() -> list[dict]:
    with _client() as client:
        token = access_token(client)
        resp = _get_with_retry(
            client,
            "/api/course/courses/v1/study",
            params={"types": "Theory,Train"},
            headers={"X-Access-Token": token},
        )
        if resp.status_code == 401:
            raise NeedsLogin("U+ 会话失效, 先跑 campus uplus login")
        payload = resp.json()
        items = payload.get("data") or payload.get("rt") or []
        if isinstance(items, dict):
            items = items.get("list") or items.get("records") or []
        return items if isinstance(items, list) else []


def homeworks(course_id: str) -> list[dict]:
    with _client() as client:
        token = access_token(client)
        resp = _get_with_retry(
            client,
            "/api/course/homeworks/published/student",
            params={"courseId": course_id, "pageSize": 100, "pageNum": 1},
            headers={"X-Access-Token": token},
        )
        if resp.status_code == 401:
            raise NeedsLogin("U+ 会话失效, 先跑 campus uplus login")
        payload = resp.json()
        return payload.get("data") or []


def _get_with_retry(client: httpx.Client, path: str, **kwargs) -> httpx.Response:
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            return client.get(path, **kwargs)
        except (httpx.TimeoutException, httpx.TransportError) as exc:
            last_exc = exc
            if attempt < 2:
                import time

                time.sleep(1.0 + attempt)
    raise last_exc or RuntimeError("U+ 请求失败")


def published_detail(published_id: str) -> dict:
    """获取单个已发布作业详情."""
    with _client() as client:
        token = access_token(client)
        resp = _get_with_retry(
            client,
            f"/api/course/homeworks/published/{published_id}/student",
            headers={"X-Access-Token": token},
        )
        if resp.status_code == 401:
            raise NeedsLogin("U+ 会话失效, 先跑 campus uplus login")
        payload = resp.json()
        return payload.get("data") or {}


def homework_questions(homework_id: str) -> list[dict]:
    """获取作业题目列表."""
    with _client() as client:
        token = access_token(client)
        resp = _get_with_retry(
            client,
            "/api/course/homeworkQuestions/student",
            params={"homeworkId": homework_id},
            headers={"X-Access-Token": token},
        )
        if resp.status_code == 401:
            raise NeedsLogin("U+ 会话失效, 先跑 campus uplus login")
        payload = resp.json()
        data = payload.get("data") or []
        return data if isinstance(data, list) else []


def question_detail(question_id: str) -> dict:
    """获取题目详情 (含题干与已保存草稿)."""
    with _client() as client:
        token = access_token(client)
        resp = _get_with_retry(
            client,
            f"/api/course/homeworkQuestions/{question_id}/student/detail",
            headers={"X-Access-Token": token},
        )
        if resp.status_code == 401:
            raise NeedsLogin("U+ 会话失效, 先跑 campus uplus login")
        payload = resp.json()
        return payload.get("data") or {}


def _due(item: dict) -> str | None:
    value = item.get("endTime")
    if isinstance(value, (int, float)) and value > 0:
        return datetime.fromtimestamp(value / 1000).strftime("%Y-%m-%d %H:%M")
    return None


def normalize(item: dict, course: dict) -> dict:
    dto = item.get("homeworkDTO") or {}
    sub_status = int(dto.get("subStatus") or 0)
    return {
        "platform": "uplus",
        "course_id": item.get("courseId"),
        "course": course.get("name") or "",
        "published_id": item.get("id"),
        "homework_id": item.get("homeworkId") or dto.get("id"),
        "title": dto.get("name") or "?",
        "due": _due(item),
        "end_time": item.get("endTime"),
        "delay_submit": item.get("delaySubmit") or 0,
        "score": dto.get("totalScore"),
        "submitted": item.get("submitTask") == 1 or sub_status != 0,
        "question_count": dto.get("questionCount"),
        "url": work_url(item),
    }


def work_url(item: dict) -> str:
    end_time = item.get("endTime") or 0
    delay = item.get("delaySubmit") or 0
    return (
        f"{BASE}/course/workAnswer/{item.get('courseId')}/{item.get('id')}/true"
        f"?isPiYue=noPiYue&delayTime=0&endTime={int(end_time)}&delaySubmit={delay}"
    )


def list_url(course_id: str) -> str:
    return f"{BASE}/course/course/{course_id}/HomeworkPage"


def collect() -> tuple[list[dict], list[dict]]:
    """返回 (作业列表, 课程列表)."""
    course_list = courses()
    rows: list[dict] = []
    for course in course_list:
        cid = course.get("id")
        if not cid:
            continue
        for item in homeworks(cid):
            rows.append(normalize(item, course))
    rows.sort(key=lambda r: (r["due"] or "9999", r["title"]))
    return rows, course_list
