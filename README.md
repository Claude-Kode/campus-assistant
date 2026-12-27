# campus-assistant

个人校园管理 agent: 把分散在教务, 实践教学, U+, 智慧树, 学习通, 对分易, 学堂在线上的
课表 / 考试 / 成绩 / 作业 / 调课通知采集到本地, 生成日程表, 课表 Markdown, 作业清单.

日常查询走固定命令, 不调 LLM, 0 token. 只有需要人机校验 (滑块 / 扫码) 时才弹窗口.

## 快速开始

```powershell
uv sync --locked
uv run playwright install chromium
uv run camp init          # 从 examples/ 生成本机 config 和 vault 模板
uv run camp --help
```

完整安装, 配置, 登录, 命令和排障说明见 [docs/使用手册.md](docs/使用手册.md).

`camp init` 之后按需修改:

- `config/app.json`: 平台 URL, 教务学期参数, 导出目录, 排除课程, 智慧树课程等
- `config/semester.json`: 当前学期, 开学日, 周数, 作息时间, 节假日
- `vault/credentials.json`: 学号, 手机, 密码, 各平台覆盖密码, SMTP 授权码

运行数据默认放在项目根目录的 `config/`, `vault/`, `data/`, `.auth/`;
也可以用环境变量 `CAMP_HOME` 指向单独的数据目录 (例如个人配置目录).
代码里不写死账号, 密码, 平台地址和绝对路径.

## 能干啥

| 领域 | 命令 | 说明 |
|---|---|---|
| 初始化 | `camp init` | 从 examples/ 生成本机配置模板 |
| 个人信息 | `camp profile` | 显示学号 / 手机 (脱敏) / 密码长度 |
| 校历 | `camp semester [--all]` | 学期起始 / 当前周次 / 节假日 / 校历事项 |
| 教务 | `camp exams` | 实时查考试安排 |
| 教务 | `camp scores [--all]` | 成绩 / 学分 / 加权平均 / 绩点 |
| 教务 | `camp courses` | 本学期课程总表 |
| 教务 | `camp refresh` | 检查并拉起 aTrust -> 续期 TGC -> 查考试 |
| 课表 | `camp kb [--week N] [--layout v\|h]` | 理论课 + 实验课合并课表, 导出 Markdown |
| 日程 | `camp cal add/week/day/ls/rm/export/import` | 日程表读写, 支持每周重复与一次性; `cal export --ics` 导出可导入手机系统日历的 .ics |
| 热点实时日程 | `camp hotspot` | 局域网 HTTP + SSE 实时推送 + UDP 发现 (:8767) + 日程 CRUD API (`POST /api/events` 新建, `POST/PATCH/DELETE /api/events/{id}` 改删) |
| 安卓桌面小组件 | `android/` | 独立仓库 https://github.com/Claude-Kode/camp-calendar (`android/` 为同步镜像); 轻量原生 App `Camp Calendar`, 英文界面, 默认深色可一键切浅色; 内置节日表 `res/raw/holidays.json`, App 主页为月历 (左右滑切月动画, 无箭头按钮) + 当日日程预览; 继续上滑以动画全屏进入 `Time Management` (按时间排序的紧凑卡片, 左右滑切日期, 右下角 `+` 新建日程); 支持离线新增/编辑/删除和恢复连接后自动同步 (语音识别需电脑); 小组件始终显示今天起连续 N 天 (默认 7, 主页右上角 `⋮` 菜单里的 `Widget Days` 弹窗可用滚轮调 7-14 天, 空日期也显示日期和 `No events`) 并用异色小字显示节日; 标题栏 `Light`/`Dark` + `Voice` + `Sync`, 点标题进 App 主页; App 右上角只有小号 `Voice` 与 `⋮` 菜单; 语音无弹窗: 小组件点 `Voice` 原地静默录音再点 `Send` 发送 (不跳 App), App 内按住 `Voice` 松开即发送并内联显示结果; 单击条目弹编辑面板 (含删除), 离线编辑+刷新同步, SSE 自动刷新; 首次使用需用 Android SDK 构建并用 adb 安装, 见 `android/README.md` |
| 语音/AI 改日程 | `POST /api/agent/voice` / `POST /api/agent/chat` | 电脑端用 DeepSeek `/v1/tools/asr` + `deepseek-flash` 工具调用直接增删改日程 (删除不二次确认), 需要环境变量 `DEEPSEEK_API_KEY` |
| 作业 | `camp hw list` | 五个平台未交作业汇总, 导出 `作业清单.md` |
| 作业 | `camp hw submit <url> --file X [--yes]` | U+ 附件作业提交 (默认 dry-run) |
| 平台 | `camp zhs / uplus / cx / dfn / xtx / sjjx` | 各平台登录与专用采集 |
| 网络 | `camp net status/up/ensure` | aTrust 隧道与教务会话检查 |
| 探测 | `camp probe run/list/show` | 抓包录制, 开发期用 |
| AI 答题桥接 | `camp bridge` | 启动本地桥接服务 127.0.0.1:8765, 调 opencode run 解题 |
| 智慧树任务 | `camp zhs-auto status --course N` / `camp zhs-auto courses` / `tasks --course N` / `run --course N --dry-run` | 课程与任务发现, 深层自动答题/作业/评测执行 |
| 多平台任务 | `camp task --platform <platform> courses / tasks --course <N> / status / run` | 平台 key: `zhihuishu`, `uplus`, `chaoxing`, `duifene`, `xuetangx`; `zhs-auto` 保留为智慧树兼容入口 |
| 实验产物 | `camp task --platform <platform> run --course <N> --keep-artifacts / --discard-artifacts` | 任务要求提交代码时保留过程产物到 `<作业根>/<科目>/<作业名>/`, 不明确时 run 前询问 |
| 平台核验 | `camp task verify --all --timeout 600` | 每个平台弹出科目选择窗口, 选课后自动进入作业列表并打开具体作业内容供人工核验 |
| 解题用量 | `camp token-stats` | 查看 AI 解题 token 用量汇总 |

## 平台覆盖

| 平台 | 采集内容 | 登录方式 | 备注 |
|---|---|---|---|
| 教务 (jwxt) | 课表 / 考试 / 成绩 / 课程总表 | CAS 钉钉扫码 + TGC | 需 aTrust 隧道 |
| 实践教学 (sjjx) | 实验课表 / 调停课通知 | CAS TGC 换票 | 需 aTrust 隧道 |
| U+ (EduPlus) | 作业 / 实验 | 学号 + 密码 | 需 aTrust 隧道 |
| 智慧树 | 作业 / 任务 | 学号 + 密码 + 滑块 | 滑块手动拖 |
| 学习通 | 待办作业 | 手机号 + 密码 | |
| 对分易 | 各课程作业 | 手机号 + 密码 | session 短, 采集时自动重登 |
| 学堂在线 | 课程 / 作业 / 考试 | 手机号 + 密码 + 滑块 | 系统 DPI 150% 需强制 scale=1 |

## 代码结构

```
camp/
  cli.py              所有子命令入口
  config.py           ROOT / CAMP_HOME / 目录常量
  settings.py         config/app.json 读取, examples/app.json 兜底
  credentials.py      vault/credentials.json 与环境变量
  registry.py         平台登记表 (分组 / 登录策略 / 能力)
  access/             访问控制层: net.py 隧道, login/ 登录流程与登录态
    net.py
    login/            cas_qr.py cas_sms.py jwxt_tgc.py zhs.py chaoxing.py duifene.py uplus.py xuetangx.py
  adapters/           平台适配层 (每个平台一个包, 一个平台只改自己)
    base.py           PlatformAdapter 协议与 PlatformSpec
    jwxt/             课表 / 考试 / 成绩 / 课程总表
    sjjx/             实验课表 / 调课通知 / CAS 换票
    uplus/            作业与提交
    zhihuishu/  chaoxing/  duifene/  xuetangx/
  data/               本地数据层
    agenda.py         日程事实库 (data/calendar.json)
    semester.py       学期与校历 (config/semester.json)
  processing/         业务编排
    sync.py           全平台异步同步
    homework.py       跨平台作业汇总
  output/             产出层
    grid.py           课表渲染
    exporter.py      导出 Markdown / ics
    ical.py           生成 iCalendar (.ics) 日程
    mail.py           SMTP 发送
  devtools/probe/     抓包探测
  solve/              AI 解题子系统 (平台无关)
    cache.py          答案缓存与图片缓存
    validator.py      答案解析, 本地修复与校验
    normalizer.py     题干/选项 HTML 归一化, 图片占位符提取
    plain_text.py     Markdown -> 纯文本
    usage.py          opencode 事件流解析与 token 统计
    ocr.py            可选图片 OCR 缓存
    bridge.py         本地 HTTP 桥接服务 (127.0.0.1:8765)
  task/               多平台任务公共层 (平台无关)
    contracts.py      任务契约: CourseRef / TaskRef / TaskSnapshot / TaskState / JobSpec / PlatformTaskAdapter
    registry.py       平台适配器惰性注册表 (5 个作业平台)
    store.py          快照/状态读写, state_label, 跳过已完成判断
    selection.py      --only / --kind / actionable / 课程过滤
    scheduler.py      manifest 与异步调度器 (dispatch.json 状态机, 并发槽释放)
    artifacts.py      实验类任务过程产物目录解析与保留判断
    runner.py         通用 CLI 流程: courses / tasks / run / status / verify
    verify.py         浏览器交互核验 (每平台弹科目选择页)
  adapters/<platform>/task_adapter.py  各平台深层任务适配器 (zhihuishu / uplus / chaoxing / duifene / xuetangx)
  execute/
    zhihuishu/        智慧树深层执行层
      adapter.py      课程与任务发现 (onlineweb / taskAndExam)
      exam_control.py 考试页单题控制 (选择/文本填答/保存/切题)
      exam_plan.py    原始题目 -> 统一答案计划
      exam_batch.py   单页批量答题 + 断点续跑
      exam_live.py    单任务实时执行 (抓题 -> AI -> 作答 -> 提交)
      homework_live.py 作业详情页实时执行 (AI 生成 -> docx/附件 -> 提交)
      ai_eval_live.py AI 智能体评测执行
      runner.py       兼容入口 (委托 camp.task.runner)
.opencode/agents/exam-answer.md  最小答题 agent (隔离上下文)
integrations/userscripts/        油猴脚本 (AI 答题桥接前端)
docs/coursework/                 原 course-homework 说明文档
examples/             配置模板 (app.json / semester.json / credentials.json)
scripts/              一次性探测与定时脚本 (daily_exams.py 等)
```

## 数据怎么存

```
$CAMP_HOME (默认项目根目录)
  config/app.json         平台 URL / 教务参数 / 导出目录 / 排除课程 / 智慧树课程
  config/semester.json    学期与校历: 起始日 / 周数 / 作息 / 节假日
  vault/credentials.json  个人信息: 学号 / 手机 / 密码 / SMTP (gitignore)
  .auth/<平台>/           登录态 (持久化浏览器 profile 或 storage_state)
  data/raw/<平台>/        抓包快照, 原始响应, 解析器改坏时的兜底
  data/out/               解析后的缓存 (作业 json/md, 成绩, 课表导出等)
  data/cache/             答案/图片/OCR 缓存 (解题)
  data/courses/<课程>/    智慧树课程任务快照和执行状态 (保持旧布局)
  data/tasks/<平台>/<课程>/ 其它平台的课程任务快照与执行状态
  data/checkpoints/       考试批量答题断点
  data/logs/token_usage.jsonl  AI 解题 token 用量日志
  data/opencode_min/      答题用隔离 opencode 配置
  data/test_run/          实时执行器默认状态目录 (可用 ZHS_RUN_DIR 覆盖)
  data/calendar.json      日程事实库 (唯一的日程数据源)
  桌面/                   最终产物: 本周日程, 课表, 作业清单, 考试安排 ...
```

实验类任务要求提交代码或项目工程时, 过程产物默认保留到 `CAMP_HOME` 同级目录:

```
Homeworks/
  <科目>/
    <作业名>/
      <项目本体 / 源码 / 工程文件>
      artifacts/          最终报告, 压缩包, 截图等 (可选)
      .camp-task.json     来源任务元数据
```

根目录可在 `config/app.json` 的 `paths.homework_dir` 配置, 留空时使用 `CAMP_HOME.parent / "Homeworks"`.

个人信息只存在 `vault/credentials.json`, 已被 `.gitignore` 排除. 读取统一走
`camp/credentials.py` 的 `credentials.get(平台)`, 支持环境变量覆盖. 查看用
`camp profile` (密码脱敏).

URL, 教务查询参数, 导出目录, 实验产物目录, 排除课程, 智慧树课程配置都从 `config/app.json` 读取,
缺省项从 `examples/app.json` 兜底 (`camp/settings.py`).
`exports.dir` 可以写空 (用系统桌面), 相对路径 (相对 `CAMP_HOME`), 或绝对路径.
`paths.homework_dir` 留空时使用 `CAMP_HOME.parent / "Homeworks"`, 也可写相对 `CAMP_HOME` 或绝对路径.
手机端只通过 `camp hotspot` 与 Android 小组件 App 直连: App 用 UDP 8767 自动发现电脑 IP, HTTP/SSE 同步 `data/calendar.json`, 支持离线 outbox 和语音上传电脑. 旧的 GitHub Pages, Radicale/CalDAV, ICS feed, Syncthing, 看板和 PWA 已全部删除.

`config/semester.json` 是学期信息的唯一来源, 代码不再硬编码开学日或节次时间.
换学期只改这个文件:

```json
{
  "current": "2026-2027-1",
  "periods": {"1": ["08:00", "08:45"]},
  "exam_slots": [["08:00", "09:40"]],
  "semesters": [
    {
      "id": "2026-2027-1",
      "name": "2026-2027 学年第一学期",
      "start": "2026-08-31",
      "weeks": 20,
      "end": "2027-01-17",
      "holidays": [{"date": "2026-10-01", "name": "国庆节"}],
      "workdays": [{"date": "2026-10-10", "name": "国庆调休上班"}],
      "notes": [{"date": "2026-09-04", "name": "开学典礼"}]
    }
  ]
}
```

`data/calendar.json` 结构:

```json
{
  "version": 1,
  "semester_start": "2026-08-31",
  "events": [
    {
      "id": 1,
      "title": "算法分析与设计",
      "kind": "class",
      "weekday": 1,
      "weeks": [1, 2, 3],
      "start": "10:00",
      "end": "11:40",
      "place": "东11B403",
      "teacher": "杨春明",
      "source": "jwxt"
    },
    {
      "id": 25,
      "title": "数据结构综合设计 答辩",
      "kind": "event",
      "date": "2026-12-17",
      "start": "14:00",
      "end": "17:40",
      "source": "manual"
    }
  ]
}
```

- 每周重复的课用 `weekday + weeks`, 一次性的用 `date`
- `source`: `jwxt` (教务导入, 可被覆盖) / `jwxt-exam` (考试) / `manual` (手动)
- 周次由 `semester_start` 推算

## 业务逻辑

1. **访问控制**: `access/net.py` 负责 aTrust 隧道与会话检查; `access/login/` 负责各平台登录并保存登录态
2. **采集**: `adapters/` 各平台 collector 拿原始数据, 优先实时, 隧道断或会话失效时退回 `data/raw` 快照
3. **解析**: 统一成 dict 列表 (课程 / 考试 / 作业)
4. **落库**: 课表与考试写入 `calendar.json`, 作业写 `data/out/homework.md`
5. **渲染**: `output/grid.py` 合并理论课与实验课; `output/exporter.py` 导出 Markdown / ics
6. **查询**: `camp cal week` / `camp report` / `camp zhs report` 只读本地缓存, 不发网络请求

## AI 解题子系统

- `solve/` 与平台无关: 题目归一化 -> 答案缓存 -> 批量调用 `opencode run` (隔离配置 + 最小 `exam-answer` agent) -> 本地校验 -> 只重问失败题 -> 纯文本输出.
- `execute/zhihuishu/` 负责浏览器执行: 任务发现, 考试/作业/评测抓取, 填答和提交; 结果按课程落在 `data/courses/`.
- 本地桥接: `camp bridge` 提供 `POST /answer`, `/answer/batch`, `GET /health`, `/stats`; 油猴脚本默认请求 `http://127.0.0.1:8765`.
- 平台地址/凭据/数据目录全部走 `config/app.json`, `config/semester.json`, `vault/credentials.json`, `CAMP_HOME` 和 `AUTH_DIR`, 不写死绝对路径.
- 真实执行前建议先 `uv run camp zhs-auto run --course N --dry-run` 查看任务清单; 真正提交前需用户确认.
- 静态辅助脚本可用 `python -m camp.execute.zhihuishu.exam_plan ...`, `python -m camp.execute.zhihuishu.exam_batch ...` 等模块方式运行.

## 约束

- 采集只做采集, 不调 LLM (解题只在 solve/ 和 execute/ 的深层流程里)
- 原始响应落盘, 改解析器不用重新登录
- 登录态按平台隔离
- 查询与采集分离, 查询不发网络请求
- 不代拖滑块, 不猜凭据, 不代写作业
- 代码里不写死绝对路径, 平台地址, 账号密码; 路径从 `ROOT` / `CAMP_HOME` 派生

## 当前已知限制

- aTrust 隧道断时教务 / U+ / sjjx 不可用
- 智慧树登录态失效时需重新运行 `camp zhs login` (滑块人工完成)
- 学堂在线《大学物理实验》为试学, 后续作业需学币兑换
- 评教列表接口返回空, 未接入
