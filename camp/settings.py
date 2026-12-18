"""应用配置: config/app.json.

URL、教务查询参数、导出目录都从这里读, 代码里不再散落硬编码.
用户配置优先, 缺省项从仓库的 examples/app.json 兜底.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from urllib.parse import urlparse

from camp.config import CONFIG_DIR, DATA_DIR, EXAMPLES_DIR, HOME

PATH = CONFIG_DIR / "app.json"
EXAMPLE_PATH = EXAMPLES_DIR / "app.json"

FALLBACK: dict = {
    "urls": {},
    "jwxt": {},
    "exports": {"dir": ""},
}


def _read(path: Path) -> dict:
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return data if isinstance(data, dict) else {}


def _merge(base: dict, user: dict) -> dict:
    merged = copy.deepcopy(base)
    for section, value in user.items():
        if isinstance(value, dict) and isinstance(merged.get(section), dict):
            merged[section].update(value)
        else:
            merged[section] = value
    return merged


def load() -> dict:
    base = _merge(FALLBACK, _read(EXAMPLE_PATH))
    user = _read(PATH)
    return _merge(base, user)


def section(name: str) -> dict:
    value = load().get(name)
    return value if isinstance(value, dict) else {}


def url(key: str) -> str:
    value = (load().get("urls") or {}).get(key)
    if not value:
        raise RuntimeError(
            f"缺少配置 urls.{key}: 在 {PATH} 中补充, 或参考 {EXAMPLE_PATH}"
        )
    return str(value)


def host(key: str) -> str:
    """取 URL 配置对应的域名, 给 cookie 域名匹配等场景用."""
    return urlparse(url(key)).hostname or ""


def value(section_name: str, key: str, default=None):
    return section(section_name).get(key, default)


def jwxt_params() -> dict:
    return dict(section("jwxt"))


def export_dir() -> Path | None:
    raw = (load().get("exports") or {}).get("dir") or ""
    if not raw:
        return None
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = HOME / path
    return path


def homework_dir() -> Path:
    """实验类任务过程产物根目录.

    配置 paths.homework_dir 优先; 相对路径相对 CAMP_HOME.
    未配置时使用 CAMP_HOME 同级目录 Homeworks.
    """
    raw = str((load().get("paths") or {}).get("homework_dir") or "").strip()
    if raw:
        path = Path(raw).expanduser()
        if not path.is_absolute():
            path = HOME / path
        return path
    return HOME.parent / "Homeworks"


def _configured_path(key: str, default: Path) -> Path:
    raw = str((load().get("paths") or {}).get(key) or "").strip()
    if not raw:
        return default
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = HOME / path
    return path


def radicale_calendar_dir() -> Path:
    """Radicale 日历集合目录; 默认 data/radicale/.../camp/camp-calendar."""
    return _configured_path(
        "radicale_calendar",
        DATA_DIR / "radicale" / "collections" / "collection-root" / "camp" / "camp-calendar",
    )


def board_dir() -> Path:
    """同步到手机按天看板目录; 默认 data/board."""
    return _configured_path("board_dir", DATA_DIR / "board")


def publish_dir() -> Path:
    """托管用静态 feed 输出目录; 默认 data/publish."""
    return _configured_path("publish_dir", DATA_DIR / "publish")


def sync_hook() -> Path | None:
    """可选: camp cal sync 写完本地文件后执行的后置同步脚本."""
    raw = str((load().get("paths") or {}).get("sync_hook") or "").strip()
    if not raw:
        return None
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = HOME / path
    return path


def phone_adb() -> str:
    """可选: 手机无线 ADB 地址, 例如 192.168.17.105:5555 或 Tailscale IP:5555."""
    return str((load().get("paths") or {}).get("phone_adb") or "").strip()


def excluded_courses() -> list[str]:
    raw = load().get("exclude_courses") or []
    return [str(x) for x in raw if str(x).strip()]


def zhihuishu() -> dict:
    return section("zhihuishu")
