"""平台适配器协议与平台描述.

新增平台时的约定:
    1. 在 campus/adapters/<platform>/ 下实现采集 (复杂平台) 或单个 <platform>.py
    2. 在 campus/registry.py 登记 PlatformSpec
    3. 访问控制统一走 campus/access, 不要在适配器里自己管理凭据和隧道

适配器只负责"这个平台怎么拿数据 / 怎么提交", 返回统一的 dict 结构;
上层查询, 同步, 后续的解题流程不感知平台差异.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol, runtime_checkable


@dataclass(frozen=True)
class PlatformSpec:
    key: str
    name: str
    group: str                      # academic / homework / gateway
    login: str                      # 登录策略: cas / password / manual / ...
    gateway: str | None = None      # 前置网关, 例如 atrust
    capabilities: tuple[str, ...] = field(default_factory=tuple)


@runtime_checkable
class PlatformAdapter(Protocol):
    """适配器最小契约 (浅层列表 / 深层收集 / 提交 均可选实现)."""

    spec: PlatformSpec

    def list_tasks(self, ctx: Any, **kwargs: Any) -> list[dict]:
        """浅层: 返回未完成/全部任务列表."""
        ...

    def collect_task(self, ctx: Any, task: dict) -> dict:
        """深层: 进入单条任务, 返回题目或长任务描述."""
        ...

    def submit(self, ctx: Any, task: dict, plan: dict) -> dict:
        """提交: 按答案计划填答并提交."""
        ...
