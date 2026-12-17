# task 多平台接入交接 (历史)

注: 本文件是任务模块多平台接入前的交接说明, 相关多平台 task 代码现已实现, 使用方式见 `docs/使用手册.md` 和 `README.md`.

## 项目现状

- 项目根目录: 仓库根目录
- 已合并 `campus-agent` 与 `campus-coursework-agent`, 两个旧项目保持不动
- 路径由 `campus/config.py` 的 `ROOT` 计算, 运行数据默认在项目根目录, 可用 `CAMPUS_HOME` 覆盖
- 配置在 `config/app.json` 与 `config/semester.json`, 缺省项由 `examples/` 兜底
- 凭据在 `vault/credentials.json` (gitignore), 环境变量优先; 不在代码或文档中写密码
- 依赖锁定在 `uv.lock`, 使用 `uv sync --locked`, Playwright 与已安装浏览器版本匹配

## 代码分层

- `campus/access/`: `net.py` 隧道, `login/` 各平台登录, `session.py` 统一登录态路径和账号资料
- `campus/adapters/`: 查询类平台适配器 `jwxt / sjjx / uplus / zhihuishu / chaoxing / duifene / xuetangx`, `base.py` 目前只有最小协议占位
- `campus/data/`: `agenda.py` 日程事实, `semester.py` 校历
- `campus/processing/`: `sync.py` 全平台同步, `homework.py` 作业汇总与可提交过滤
- `campus/output/`: `grid.py` 课表渲染, `exporter.py` 导出, `mail.py` 邮件
- `campus/solve/`: 平台无关解题层
  - `cache.py` 答案/图片缓存
  - `validator.py` 答案解析和校验
  - `normalizer.py` 题干归一化
  - `plain_text.py` Markdown 转纯文本
  - `usage.py` token 统计
  - `ocr.py` / `ocr_worker.py` 可选 OCR
  - `bridge.py` 本地 HTTP 桥接 `127.0.0.1:8765` (`/health /stats /answer /answer/batch`)
- `campus/execute/zhihuishu/`: 智慧树深层执行层
  - `adapter.py` 课程与任务发现
  - `exam_control.py` / `exam_plan.py` / `exam_batch.py` / `exam_live.py`
  - `homework_live.py` / `ai_eval_live.py`
  - `runner.py` 课程发现, 任务抓取, 异步执行, 进度查询
- `.opencode/agents/exam-answer.md`: 最小答题 agent (隔离上下文)
- `integrations/opencode/campus.md`: `/campus` command 模板; `integrations/userscripts/`: 油猴脚本
- `docs/coursework/`: 原 course-homework 的说明文档

## 已实现的关键行为

- `uv run campus bridge`: 启动本地 AI 答题桥接
- `uv run campus zhs-auto courses`: 发现智慧树课程
- `uv run campus zhs-auto tasks --course N`: 刷新课程任务快照
- `uv run campus zhs-auto run --course N ...`: 默认后台异步调度, 立即返回
  - 选项: `--dry-run`, `--only 1,2`, `--kind exam|homework`, `--limit N`, `--concurrency N`, `--use-cache`, `--wait`, `--fresh`
  - 默认跳过本地状态为已提交完成的任务; `--fresh` 强制重跑
- `uv run campus zhs-auto status --course N`: 显示调度器状态, 队列/运行/等待人工数量, 每任务状态与完成/更新时间 (`--all`, `--json`)
- 异步调度:
  - manifest 和 `dispatch.json` 在 `data/courses/<course_id>_<class_id>/`
  - worker 状态写入 `task_<task_id>.json`
  - worker 写入终态 (`done / failed / not_submitted`) 后调度器立即释放并发槽; 失败但保留页面等 `.stop` 文件的 worker 记为 `waiting`, 不阻塞队列
- `campus solve` 统计: `uv run campus token-stats`
- 智慧树登录修复:
  - 登录页默认可能停在"账号登录"tab, 不能只靠 `.el-form-item.school` 判断是否已登录
  - 协议复选框已勾选时不重复点击; 兼容登录后弹出协议窗口 (窗口二), 关闭后焦点切回主窗口
- 智慧树任务发现: 点击"任务·作业·考试"tab 需要等待 hydrate 并重试; 任务卡片渲染和 taskList 接口都要等待
- 作业统计: `hw list` 只统计可提交 (未结束或可补交) 的任务

## 已知坑

- 智慧树任务缓存 `data/out/zhihuishu-probability/tasks.json` 由 `campus zhs list` 或 `campus sync` 写; 之前 sync 漏写已修复
- 已完成任务平台通常不再可提交; `run` 只选 `actionable` 任务, `--fresh` 只能重跑平台仍允许的任务
- 失败进入考试页的 worker 会保留浏览器等待 `task_<id>.stop`, 不会自动关闭 (避免平台视为提交); 需要时手动创建 stop 文件或清理进程
- 真实执行前先 `--dry-run` 给用户确认; 需要桥接先启动 `campus bridge`
- `campus zhs-auto --help` 会被 Typer 拦截; 看 runner 帮助用 `uv run python -m campus.execute.zhihuishu.runner --help`
- 原 `data/cache`, `data/courses`, `data/logs`, `data/opencode_min` 已从旧项目复制到新 `data/`
- 当前智慧树测试账号在 `vault/credentials.json` 的 `platforms.zhihuishu`, 旧登录 profile 备份在 `.auth/zhihuishu.bak-*`

## 下一步: task 模块多平台接入

目标: 把当前只支持智慧树的 task 流程抽成多平台可接入架构, 保持现有智慧树命令和行为不回归.

建议方向:
1. 在 `campus/adapters/base.py` (或新建 `campus/task/contracts.py`) 定义统一契约:
   - `TaskRef`: 平台, 课程, task_id, 类型 (exam/homework/ai_eval), 标题, 入口链接, 元数据
   - `TaskState`: 状态, 提交标志, 开始/更新/完成时间, 错误, 产物路径
   - `PlatformTaskAdapter` 协议: `list_courses`, `list_tasks`, `collect_task`, `execute_task` (可选提交), 平台差异封装在适配器
2. 把 `execute/zhihuishu/runner.py` 中平台无关部分 (manifest, 异步调度器, 状态/进度查询, 跳过已完成, 并发槽释放) 抽到通用 task runner; 智慧树特有命令构造, 任务分类 (detail URL), 登录态参数放进智慧树适配器
3. 平台配置: 新增平台仍遵循"一个适配包 + 配置项/登录策略", 地址 URL 放 `config/app.json`, 凭据放 `vault/credentials.json`, 路径只用 `DATA_DIR` / `CAMPUS_HOME`
4. 后续平台 (如学习通/对分易/学堂在线/U+) 的浅层列表走现有 `campus/adapters/`, 深层执行按需实现 `execute/<platform>/`; `campus/solve/` 保持平台无关
5. CLI 统一入口可设计为 `campus task ...` 或保留 `zhs-auto` 别名; 同步更新 `integrations/opencode/campus.md`, 全局 `/campus` command 和 `campus` skill
6. 先保持测试可运行: 导入所有模块, 离线解析/校验, 异步调度状态测试, 智慧树 dry-run 不回归

## 交接注意事项

- 不要在对话中粘贴账号密码; 凭据只在 `vault/credentials.json`
- 改代码前先看 `AGENTS.md` 和 `README.md`; 写日程/任务只走 CLI
- 真实提交类任务必须先 `--dry-run` 并让用户确认
- 原 `campus-agent` 与 `campus-coursework-agent` 项目未合并进本仓库
