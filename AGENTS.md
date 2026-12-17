# campus

个人校园管理 agent: 采集教务, 实践教学, U+, 智慧树, 学习通, 对分易, 学堂在线的数据,
生成课表, 日程表, 作业清单. 在项目根目录运行命令:

```powershell
uv run campus --help
```

## 常用命令

| 场景 | 命令 |
|---|---|
| 首次初始化配置 | `uv run campus init` |
| 个人信息 | `uv run campus profile` |
| 校历 / 周次 | `uv run campus semester` |
| 本周日程 | `uv run campus cal week` |
| 某天日程 | `uv run campus cal day -d 2026-12-17` |
| 未来 N 天 | `uv run campus cal ls -n 14` |
| 加日程(一次性) | `uv run campus cal add 标题 --date 2026-12-17 --time 14:00-17:40 --place X` |
| 加日程(每周) | `uv run campus cal add 标题 --weekday 3 --weeks 1-16 --time 19:00-21:30` |
| 改日程 | `uv run campus cal edit <id> --time/--place/--title/--weeks` |
| 删日程 | `uv run campus cal rm <id>` |
| 停一次课 / 整门暂停 | `uv run campus cal skip <id> --week 16` / `--pause` / `--resume` / `--undo` |
| 导出日程 (任意天数) | `uv run campus cal export --date YYYY-MM-DD --days N` |
| 生成课表 | `uv run campus kb --week 16` 或 `uv run campus kb` (整学期) |
| 作业清单 | `uv run campus hw list` |
| 考试 | `uv run campus exams` |
| 成绩 | `uv run campus scores` |
| 隧道/会话 | `uv run campus net status` |
| 全量刷新 | `uv run campus refresh` |
| 全平台同步 | `uv run campus sync` |
| 启动 AI 答题桥接 | `uv run campus bridge` |
| 智慧树课程/任务发现 | `uv run campus zhs-auto courses` / `uv run campus zhs-auto tasks --course N` |
| 智慧树任务执行 | `uv run campus zhs-auto run --course N --dry-run` (确认后去掉 `--dry-run`) |
| 多平台任务 | `uv run campus task --platform <zhihuishu\|uplus\|chaoxing\|duifene\|xuetangx> courses / tasks --course N / status / run` |
| 平台交互核验 | `uv run campus task verify --all --timeout 600` (每平台弹出科目选择页, 选课后打开具体作业供人工核验) |
| AI 解题用量 | `uv run campus token-stats` |

## 数据位置

所有运行数据默认在项目根目录, 也可以用环境变量 `CAMPUS_HOME` 指到别的目录:

- `$CAMPUS_HOME/config/app.json`: 平台 URL, 教务查询参数, 导出目录, 排除课程等
- `$CAMPUS_HOME/config/semester.json`: 学期与校历, 开学日 / 周数 / 作息 / 节假日
- `$CAMPUS_HOME/vault/credentials.json`: 学号 / 手机 / 密码 (gitignore, 不在源码里), 也支持 `CAMPUS_STUDENT_ID` / `CAMPUS_PHONE` / `CAMPUS_PASSWORD` 环境变量
- `$CAMPUS_HOME/data/calendar.json`: 日程事实库, `events[]` 每条有 `id`
- `$CAMPUS_HOME/data/raw/<平台>/`: 抓包快照和原始响应
- `$CAMPUS_HOME/data/out/`: 解析后的缓存和导出归档
- `$CAMPUS_HOME/.auth/<平台>/`: 登录态
- 导出图默认到桌面, 可在 `config/app.json` 的 `exports.dir` 改成相对 `$CAMPUS_HOME` 的路径

配置模板在 `examples/`, 不放进代码: `examples/app.json`, `examples/semester.json`, `examples/credentials.json`.
`campus init` 会把模板复制到本机配置目录, 已存在的文件不覆盖.

## 代码分层

```
campus/
  cli.py           所有子命令入口
  config.py        ROOT / CAMPUS_HOME / 各类目录常量
  settings.py      config/app.json 读取与兜底 (examples/app.json)
  credentials.py   vault/credentials.json 与环境变量
  registry.py      平台登记表 (分组 / 登录策略 / 能力)
  access/          访问控制层: net.py 隧道, login/ 各平台登录态, devtools/probe 抓包探测
  adapters/        平台适配层: jwxt / sjjx / uplus / zhihuishu / chaoxing / duifene / xuetangx
  data/            本地数据层: agenda.py 日程事实, semester.py 校历
  processing/      业务编排: sync.py 全平台同步, homework.py 跨平台作业汇总
  output/          产出层: grid.py 课表渲染, exporter.py 导出, mail.py 邮件
  solve/           AI 解题子系统: cache/validator/normalizer/bridge/usage/ocr
  task/            平台无关任务层: contracts/registry/store/selection/scheduler/runner/verify
  adapters/<platform>/task_adapter.py 各平台深层任务适配器 (zhihuishu/uplus/chaoxing/duifene/xuetangx)
  execute/zhihuishu/ 智慧树深层执行: adapter, exam_control/plan/batch/live, homework_live, ai_eval_live, runner (兼容 shim)
.opencode/agents/exam-answer.md  最小答题 agent (隔离上下文)
integrations/userscripts/        油猴脚本
```

## 规则

- 写日程一律用 `campus cal ...` 命令, 不要直接改 `calendar.json` (保证 id 和格式)
- 读日程可直接读 `data/calendar.json` 或 `campus cal week`
- 作业只能抓题/讲思路/检查, 不代写不代交; `hw submit --yes` 必须用户明确确认
- 智慧树深层任务用 `zhs-auto` 或 `campus task --platform zhihuishu`: 先 `--dry-run` 给用户确认, 真正执行/提交前需用户同意; 需要先启动 `campus bridge`
- 其它平台的深层执行尚未接入, `campus task --platform <p> courses/tasks/verify` 可用; `verify` 会打开有头浏览器供人工核验, 不做任何提交
- 登录遇到滑块/扫码/验证码, 脚本只填表单, 人机校验由用户完成
- 采集只做采集, 不调 LLM; 查询只读本地缓存
- 路径一律相对项目根目录或 `CAMPUS_HOME`, 不在代码里写死绝对路径, 平台地址, 账号密码
- 图片模板: `assets/templates/kb-template.png` (脚本 `scripts/make_template.py`)
- 排除名单在 `config/app.json` 的 `exclude_courses` (教务课表与课表渲染共用)

## 触发

- 固定查询: 桌面 bat 或定时任务, 0 token
- 口头增删改查: OpenCode 聊天, 由 `campus` skill / `/campus` 路由到上面命令
