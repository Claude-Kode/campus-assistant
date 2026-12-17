"""多平台任务执行层.

- contracts: 平台无关的任务契约与适配器协议
- store: 快照/状态文件读写
- selection: 任务筛选
- scheduler: manifest 与异步调度器
- runner: 通用 CLI 流程
- registry: 平台适配器惰性注册表
- verify: 浏览器交互核验
"""
