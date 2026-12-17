"""任务平台适配器惰性注册表.

避免在 CLI 启动时导入 playwright 等重型依赖, 只有真正执行某个平台的命令时才加载适配器.
"""

from __future__ import annotations

import importlib

from campus.task.contracts import PlatformTaskAdapter, TaskError

_ADAPTERS: dict[str, tuple[str, str]] = {
    "zhihuishu": ("campus.adapters.zhihuishu.task_adapter", "ZhihuishuTaskAdapter"),
    "uplus": ("campus.adapters.uplus.task_adapter", "UplusTaskAdapter"),
    "chaoxing": ("campus.adapters.chaoxing.task_adapter", "ChaoxingTaskAdapter"),
    "duifene": ("campus.adapters.duifene.task_adapter", "DuifeneTaskAdapter"),
    "xuetangx": ("campus.adapters.xuetangx.task_adapter", "XuetangxTaskAdapter"),
}

_ALIASES = {
    "zhs": "zhihuishu",
    "dfn": "duifene",
    "cx": "chaoxing",
    "xtx": "xuetangx",
}


def available_platforms() -> list[str]:
    return list(_ADAPTERS)


def canonical_key(platform: str) -> str:
    key = str(platform or "").strip().lower()
    return _ALIASES.get(key, key)


def get_adapter(platform: str) -> PlatformTaskAdapter:
    key = canonical_key(platform)
    if key not in _ADAPTERS:
        raise TaskError(f"未知任务平台: {platform}, 可选: {', '.join(_ADAPTERS)}")
    module_name, cls_name = _ADAPTERS[key]
    module = importlib.import_module(module_name)
    adapter = getattr(module, cls_name)()
    if not isinstance(adapter, PlatformTaskAdapter):
        raise TaskError(f"平台适配器未实现 PlatformTaskAdapter 协议: {module_name}.{cls_name}")
    return adapter
