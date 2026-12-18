---
description: 校园学习生活辅助系统入口: 查询 / 增删改日程, 刷新课表/考试/成绩/作业
---

$ARGUMENTS

这是 `/camp` 入口. 项目位于 `<CAMP_PROJECT_DIR>` (安装时替换为实际路径).
执行命令时把 workdir 设为项目目录, 运行 `uv run camp ...`;
若工具不支持 workdir, 用 `uv run --directory <CAMP_PROJECT_DIR> camp ...`.

## 每次查询必须先问用户

收到查询类请求 (日程 / 课表 / 考试 / 成绩 / 作业) 时, **不要直接执行查询**, 先向用户提问:

1. 先问: "是否先更新所有平台的最新信息?"
   - 用户同意: 先运行 `uv run camp sync --force`, 完成后继续查询; 如果输出里有 `needs_*` 需要人工登录, 告诉用户并继续用本地缓存.
   - 用户拒绝: 直接读本地缓存查询, 不联网.
2. 再问产物形式, 按请求类型区分:
   - **作业清单**: 不用问产物形式. 只在对话里给出文本 + 每个科目的直通链接; 不导出图片, 不展示 `homework.md` 路径或其它文件产物.
   - **日程**: 问 "日程要文字描述还是导出图片?" 选项: 文字描述 / 导出图片 / 两者都要.
     - 文字描述: 只输出紧凑文字日程.
     - 导出图片: 用 `uv run camp cal export --date YYYY-MM-DD --days N` 生成 md + png (按天为单位, 支持任意天数; 未指定起始日期默认今天, 未指定天数默认 1 天), 把图片路径告诉用户.
   - **课表 / 考试 / 成绩等其它查询**: 问 "产物要什么形式? 可选: 导出图片 / 简短的纯文本描述 / 两者都要 / 都不需要".
     - 导出图片: 查询后按类型执行对应导出 (见下表), 把产物路径告诉用户.
     - 简短的纯文本描述: 只输出一段简短的纯文本摘要, 短句分行, 不用 Markdown 表格 / 标题 / 粗体 / 代码块, 不生成文件.
     - 两者都要: 导出图片后再附一段简短的纯文本描述.
     - 都不需要: 只用 `--no-export` 或只读命令查询, 给最少结论.

问题顺序不能省. 如果用户在一条消息里已经明确回答了 (例如 "更新并导出图片" 或 "不更新, 只要简短纯文本"), 就不用重复问.

## 路由

| 用户意图 | 命令 | 导出图片 |
|---|---|---|
| 看本周 / 某天 / 未来几天日程 | `uv run camp cal week` / `cal day -d YYYY-MM-DD` / `cal ls -n 14` | 任意天数: `uv run camp cal export --date YYYY-MM-DD --days N` 生成 md + png |
| 查校历 / 周次 / 节假日 | `uv run camp semester` | 无图片产物 |
| 生成课表 (本周 / 整学期) | `uv run camp kb --week N` / `uv run camp kb` | 默认导出 md + png; 不导出时加 `--no-export` |
| 查考试安排 | `uv run camp report` (读缓存, 不发网络); 要最新才 `camp exams` | `uv run camp exam-export` 生成 md + jpg |
| 查成绩 | `uv run camp scores --no-export` | 同意导出时用 `uv run camp scores --export` 生成 md + jpg |
| 查作业清单 | `uv run camp hw list --no-export` | 只回对话文本 + 每个科目的直通链接, 不导出图片, 不报文件路径 |
| 加一次性日程 | `uv run camp cal add "标题" --date YYYY-MM-DD --time 08:00-09:40 --place "地点"` | 可选 `uv run camp cal export --date YYYY-MM-DD --days 1` |
| 加每周重复日程 | `uv run camp cal add "标题" --weekday 3 --weeks 1-16 --time 19:00-21:30 --place "地点"` | 可选 `uv run camp cal export --date YYYY-MM-DD --days N` |
| 改日程 / 删日程 | `uv run camp cal edit <id> ...` / `uv run camp cal rm <id>` | - |
| 停一次课 / 暂停整门课 | `uv run camp cal skip <id> --week N` / `--pause` / `--resume` / `--undo` | - |
| 导出日程 (任意天数) | `uv run camp cal export --date YYYY-MM-DD --days N` | 生成 md + png, 以天为单位逐日分节 |
| 刷新 / 同步全部平台 | `uv run camp sync --force` | - |
| 查看 AI 解题用量 | `uv run camp token-stats` | - |
| 启动 AI 答题桥接 (智慧树自动答题前) | `uv run camp bridge` (保持后台运行) | - |
| 智慧树课程 / 任务发现 | `uv run camp zhs-auto courses` / `uv run camp zhs-auto tasks --course N` | - |
| 智慧树任务进度 / 完成时间 | `uv run camp zhs-auto status --course N` (显示调度器状态/队列/每任务完成时间, 不联网) | - |
| 智慧树自动答题 / 作业 / 评测 | 先 `uv run camp zhs-auto run --course N --dry-run` 确认; 同意后去掉 `--dry-run` (默认后台异步提交立即返回, 可用 `--wait` 前台等待, `--fresh` 重跑已完成) | - |
| 多平台任务 (5 个作业平台) | `uv run camp task --platform <zhihuishu\|uplus\|chaoxing\|duifene\|xuetangx> courses / tasks --course N / status / run --course N --dry-run` | - |
| 平台交互核验 | `uv run camp task verify --all --timeout 600` (每平台弹出科目选择窗口, 选课后打开具体作业供用户核验; 只读不提交) | - |
| 登录态 / 隧道 | `uv run camp net status`; 需要登录时按提示运行 `camp login cas` / `camp zhs login` 等 | - |
| 首次配置 | `uv run camp init` | - |

## 规则

- 查询前必须先问 "是否更新所有平台"; 日程再问文字还是导出图片; 作业清单不问产物形式, 只回对话文本 + 各科直通链接.
- 先执行 CLI, 再把紧凑结果直接转述给用户; 不要读 `config/`, `vault/`, `data/` 下的原始文件.
- 写日程一律用 `camp cal ...`, 不要手改 `data/calendar.json`.
- 不更新时只读本地缓存, 不要无故联网; 用户明确要最新时才用联网命令.
- 普通课程作业 (U+ 提交等) 只抓题 / 讲思路 / 检查, 不代写不代交; `hw submit --yes` 必须用户明确确认.
- 智慧树深层任务用 `zhs-auto` 或 `camp task --platform zhihuishu`: 先 `--dry-run` 展示可执行任务请用户确认, 同意后才真正运行 (需要桥接时先启动 `camp bridge`); 结果简洁转述状态和产物路径.
- `camp task --platform <p> courses/tasks/status` 可离线/在线查询 5 个平台的任务快照; 目前只有智慧树接入深层执行, 其它平台 `run` 仅支持到 `--dry-run`, `verify` 用于人工核验科目与作业打开流程, 不做任何提交.
- 实验类任务: 任务要求提交代码或项目工程时自动保留过程产物到 `<作业根>/<科目>/<作业名>/` (作业根由 `config/app.json` 的 `paths.homework_dir` 配置, 默认 `CAMP_HOME` 同级 `Homeworks`); 任务描述不明确时在 run 前询问用户, 也可显式传 `--keep-artifacts` / `--discard-artifacts`; 作业文件夹内直接放项目本体, 最终提交物放 `artifacts/`.
- 登录遇到扫码 / 滑块 / 验证码, 只提示用户手工完成, 不代拖不猜密码.
- 输出保持简短, 只给结论和必要的下一步命令; 选了纯文本描述时不要用 Markdown 排版; 导出图片时附上图片路径.
- 汇报作业清单时, 每个科目必须附上该科目的直通链接 (list_url); 不能只给文件名, 不能省略链接.
