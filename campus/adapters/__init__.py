"""平台适配器: 一个平台一个包/文件, 只负责该平台的数据获取与提交."""

from campus.adapters.base import PlatformAdapter, PlatformSpec

__all__ = ["PlatformAdapter", "PlatformSpec"]
