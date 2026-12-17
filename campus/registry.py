"""平台登记表.

与 config/app.json 的 urls 配合: 这里只描述平台的结构信息 (分组, 登录策略, 能力),
不存放账号, 密码, 平台地址. 平台地址一律从配置读取.
"""

from __future__ import annotations

from campus.adapters.base import PlatformSpec

PLATFORMS: dict[str, PlatformSpec] = {
    "atrust": PlatformSpec(
        "atrust", "aTrust 网关", "gateway", "manual",
        capabilities=("gateway",),
    ),
    "jwxt": PlatformSpec(
        "jwxt", "教务系统", "academic", "cas_qr", gateway="atrust",
        capabilities=("timetable", "exams", "scores", "courses"),
    ),
    "sjjx": PlatformSpec(
        "sjjx", "实践教学", "academic", "cas_tgc", gateway="atrust",
        capabilities=("labs", "notices"),
    ),
    "uplus": PlatformSpec(
        "uplus", "U+", "homework", "password", gateway="atrust",
        capabilities=("tasks", "submit"),
    ),
    "zhihuishu": PlatformSpec(
        "zhihuishu", "智慧树", "homework", "manual_slider",
        capabilities=("tasks", "collect", "solve", "submit"),
    ),
    "chaoxing": PlatformSpec(
        "chaoxing", "学习通", "homework", "password",
        capabilities=("tasks",),
    ),
    "duifene": PlatformSpec(
        "duifene", "对分易", "homework", "password",
        capabilities=("tasks",),
    ),
    "xuetangx": PlatformSpec(
        "xuetangx", "学堂在线", "homework", "manual_slider",
        capabilities=("tasks",),
    ),
}


def get(key: str) -> PlatformSpec | None:
    return PLATFORMS.get(key)
