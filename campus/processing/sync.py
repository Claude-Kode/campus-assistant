"""全平台异步同步.

- 记录每个平台上次成功刷新的时间 (data/out/sync-state.json)
- 默认只刷新超过 24 小时未更新的平台, --force 全部刷新
- 需要人工的登录窗口并行弹出: CAS 微信扫码 / 智慧树滑块 / 学堂在线滑块
- 自动平台并行刷新, 互不阻塞
"""

from __future__ import annotations

import json
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from campus.config import DATA_DIR

STATE = DATA_DIR / "out" / "sync-state.json"
LOCK = threading.Lock()

PLATFORMS = [
    "atrust", "jwxt", "sjjx", "uplus",
    "zhihuishu", "chaoxing", "duifene", "xuetangx",
]


def load_state() -> dict:
    if not STATE.exists():
        return {}
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def save_state(state: dict) -> None:
    STATE.parent.mkdir(parents=True, exist_ok=True)
    STATE.write_text(json.dumps(state, ensure_ascii=False, indent=2), encoding="utf-8")


def mark(key: str) -> None:
    with LOCK:
        state = load_state()
        state[key] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        save_state(state)


def due(state: dict, key: str, hours: int = 24) -> bool:
    raw = state.get(key)
    if not raw:
        return True
    try:
        last = datetime.strptime(raw, "%Y-%m-%d %H:%M:%S")
    except ValueError:
        return True
    return (datetime.now() - last).total_seconds() >= hours * 3600


def _refresh_atrust() -> str:
    from campus.access import net

    if net.ensure_tunnel(180):
        return "ok"
    return "needs_atrust"


def _refresh_jwxt() -> str:
    from campus.access import net
    from campus.access.login.cas_qr import login_via_qr
    from campus.access.login.jwxt_tgc import login_with_tgc

    if not net.tunnel_up() or not net.jwxt_reachable():
        return "needs_atrust"
    ok = net.jwxt_session_ok()
    if not ok:
        ok = login_with_tgc()
    if not ok:
        ok = login_via_qr()
    if not ok:
        return "needs_cas"

    from campus.adapters.jwxt import exams, timetable

    exams.export()
    try:
        exams.import_into_calendar(use_live=False)
    except Exception:
        pass
    try:
        timetable.fetch_kb()
    except Exception:
        pass
    return "ok"


def _refresh_sjjx() -> str:
    from campus.adapters.sjjx import labs, notices

    notices.fetch()
    labs.fetch()
    return "ok"


def _refresh_uplus() -> str:
    from campus.access.login.uplus import login as uplus_login
    from campus.adapters.uplus import homework as up

    try:
        rows, _ = up.collect()
        if rows:
            return "ok"
    except Exception:
        pass
    if uplus_login(headed=False):
        rows, _ = up.collect()
        return "ok" if rows else "empty"
    return "needs_uplus"


def _refresh_zhihuishu() -> str:
    from campus.access.login.zhs import ensure_login
    from campus.adapters.zhihuishu import tasks

    try:
        data = tasks.fetch()
        tasks.write(data)
        return "ok"
    except Exception:
        pass
    if ensure_login(timeout=600):
        data = tasks.fetch()
        tasks.write(data)
        return "ok"
    return "needs_zhs"


def _refresh_chaoxing() -> str:
    from campus.access.login.chaoxing import login as cx_login
    from campus.adapters.chaoxing import tasks

    try:
        tasks.collect()
        return "ok"
    except Exception:
        pass
    if cx_login(headed=False):
        tasks.collect()
        return "ok"
    return "needs_chaoxing"


def _refresh_duifene() -> str:
    from campus.adapters.duifene import tasks

    tasks.collect()
    return "ok"


def _refresh_xuetangx() -> str:
    from campus.access.login.xuetangx import login as xtx_login
    from campus.adapters.xuetangx import tasks

    try:
        tasks.collect()
        return "ok"
    except Exception:
        pass
    if xtx_login(headed=True, timeout=600):
        tasks.collect()
        return "ok"
    return "needs_xuetangx"


REFRESHERS = {
    "atrust": _refresh_atrust,
    "jwxt": _refresh_jwxt,
    "sjjx": _refresh_sjjx,
    "uplus": _refresh_uplus,
    "zhihuishu": _refresh_zhihuishu,
    "chaoxing": _refresh_chaoxing,
    "duifene": _refresh_duifene,
    "xuetangx": _refresh_xuetangx,
}


def run(force: bool = False, hours: int = 24, only: list[str] | None = None) -> dict:
    """返回 {platform: status}. 各平台并行, 需要人工的窗口会同时弹出."""
    state = load_state()
    todo = [p for p in PLATFORMS if (only and p in only) or (not only and (force or due(state, p, hours)))]
    skipped = [p for p in PLATFORMS if p not in todo]
    results: dict[str, str] = {}

    if not todo:
        return {"_skipped": skipped, "_todo": []}

    # aTrust 是教务 / sjjx / U+ 的前置, 先单独处理, 免得并行时其他平台直接失败
    if "atrust" in todo:
        try:
            status = _refresh_atrust()
        except Exception as exc:
            status = f"error: {type(exc).__name__}: {str(exc)[:80]}"
        results["atrust"] = status
        if status == "ok":
            mark("atrust")
        todo.remove("atrust")
        print(f"[atrust] {status}", flush=True)

    if not todo:
        return results

    with ThreadPoolExecutor(max_workers=len(todo)) as pool:
        futures = {pool.submit(REFRESHERS[p]): p for p in todo}
        for future in futures:
            p = futures[future]
            try:
                status = future.result()
            except Exception as exc:
                status = f"error: {type(exc).__name__}: {str(exc)[:80]}"
            results[p] = status
            if status == "ok":
                mark(p)
            print(f"[{p}] {status}", flush=True)

    return results
