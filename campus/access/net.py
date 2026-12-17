"""aTrust 隧道与登录态检查.

纯 Python, 不调用模型. 供 `campus net` / `campus exams` 使用.
"""

from __future__ import annotations

import json
import os
import socket
import subprocess
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

from campus import settings
from campus.config import AUTH_DIR


def atrust_tray_path() -> Path:
    """aTrust 客户端路径: 环境变量 > config/app.json paths.atrust_tray > 系统默认安装目录."""
    raw = os.environ.get("CAMPUS_ATRUST_TRAY") or settings.value("paths", "atrust_tray") or ""
    if raw:
        return Path(str(raw)).expanduser()
    program_files = os.environ.get("ProgramFiles(x86)") or os.environ.get("ProgramFiles") or ""
    return Path(program_files) / "Sangfor" / "aTrust" / "aTrustTray" / "aTrustTray.exe"


def _jwxt_base() -> str:
    parsed = urlparse(settings.url("jwxt"))
    if parsed.scheme and parsed.netloc:
        return f"{parsed.scheme}://{parsed.netloc}"
    return settings.url("jwxt").rstrip("/")


def jwxt_host() -> str:
    return settings.host("jwxt")


def _ps(command: str, timeout: int = 15) -> str:
    try:
        result = subprocess.run(
            ["powershell", "-NoProfile", "-Command", command],
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return (result.stdout or "").strip()
    except Exception:
        return ""


def atrust_status() -> str:
    """返回 aTrust VNIC 状态: Up / Not Present / Unknown."""
    out = _ps(
        "(Get-NetAdapter -InterfaceDescription '*aTrust*' -ErrorAction SilentlyContinue "
        "| Select-Object -First 1 -ExpandProperty Status)"
    )
    return out or "Unknown"


def tunnel_up() -> bool:
    return atrust_status().lower() == "up"


def jwxt_reachable(timeout: float = 4.0) -> bool:
    try:
        parsed = urlparse(settings.url("jwxt"))
        host = parsed.hostname or ""
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        if not host:
            return False
        with socket.create_connection((host, port), timeout=timeout):
            return True
    except OSError:
        return False


def atrust_running() -> bool:
    out = _ps("(Get-Process aTrustTray -ErrorAction SilentlyContinue | Measure-Object).Count")
    return out.isdigit() and int(out) > 0


def bring_to_front(title: str = "aTrust") -> bool:
    """把已存在的 aTrust 窗口恢复并置前."""
    try:
        import ctypes

        hwnd = ctypes.windll.user32.FindWindowW(None, title)
        if not hwnd:
            return False
        ctypes.windll.user32.ShowWindow(hwnd, 9)  # SW_RESTORE
        ctypes.windll.user32.SetForegroundWindow(hwnd)
        return True
    except Exception:
        return False


def launch_atrust() -> bool:
    """启动 aTrust 客户端并置前. 已运行则只置前, 不重复开进程."""
    tray = atrust_tray_path()
    if not tray.exists():
        return False
    if not atrust_running():
        subprocess.Popen([str(tray)], close_fds=True)
        time.sleep(5)
    if not bring_to_front():
        _ps("(New-Object -ComObject WScript.Shell).AppActivate('aTrust')")
    return True


def wait_tunnel(timeout: int = 180, interval: int = 3) -> bool:
    deadline = time.time() + timeout
    while time.time() < deadline:
        if tunnel_up() and jwxt_reachable():
            return True
        time.sleep(interval)
    return False


def ensure_tunnel(timeout: int = 180) -> bool:
    """隧道已通则直接返回; 否则拉起客户端并等待扫码."""
    if tunnel_up() and jwxt_reachable():
        return True
    if not tunnel_up():
        launch_atrust()
    return wait_tunnel(timeout)


def cas_tgc_expiry() -> datetime | None:
    path = AUTH_DIR / "swust-atrust" / "state.json"
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    cas_host = settings.host("cas")
    for cookie in data.get("cookies", []):
        if cookie.get("name") == "TGC" and cas_host and cas_host in (cookie.get("domain") or ""):
            expires = cookie.get("expires")
            if isinstance(expires, (int, float)) and expires > 0:
                return datetime.fromtimestamp(expires)
    return None


def jwxt_session_ok() -> bool:
    """用已保存的 jwxt cookie 打一个**需要鉴权**的接口, 判断会话是否有效.

    注意: /jw/controller/common/sykbsj/getDqzc 不需要登录也返回 code=0,
    旧实现用它探测, 导致会话失效时仍然报 ok. 这里改成查考试列表,
    未登录会返回 302 或非标准状态码 901.
    """
    import httpx

    path = AUTH_DIR / "jwxt" / "session.json"

    def load_jar() -> list[dict]:
        if not path.exists():
            return []
        try:
            return json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            return []

    jar = load_jar()
    if not jar:
        return False

    params = settings.jwxt_params()
    base_url = _jwxt_base()
    try:
        with httpx.Client(
            base_url=base_url,
            timeout=10.0,
            follow_redirects=False,
            headers={
                "User-Agent": "Mozilla/5.0",
                "X-Requested-With": "XMLHttpRequest",
                "Referer": f"{base_url}/jw-base/",
            },
        ) as client:
            for item in jar:
                if item.get("value"):
                    client.cookies.set(
                        item["name"],
                        item["value"],
                        domain=item.get("domain") or "",
                        path=item.get("path") or "/",
                    )
            resp = client.post(
                "/kwgl/kscx_cxXsksxxIndex.html",
                params={"doType": "query", "gnmkdm": "N358105"},
                data={
                    "xnm": str(params.get("xnm") or ""),
                    "xqm": str(params.get("xqm") or ""),
                    "queryModel.showCount": "1",
                    "queryModel.currentPage": "1",
                },
            )
            if resp.status_code != 200:
                return False
            return isinstance(resp.json().get("items"), list)
    except Exception:
        return False


def status_line() -> str:
    """一行摘要, 给定时任务和 CLI 用."""
    tunnel = "up" if tunnel_up() else "down"
    reachable = jwxt_reachable()
    reach = "yes" if reachable else "no"
    # 隧道没通时无法判断会话, 不要误报 expired
    session = ("ok" if jwxt_session_ok() else "expired") if reachable else "unknown"
    tgc = cas_tgc_expiry()
    tgc_text = tgc.strftime("%m-%d %H:%M") if tgc else "-"
    return f"tunnel={tunnel} jwxt={reach} session={session} tgc_exp={tgc_text}"
