# campus-assistant

个人校园管理 agent: 采集教务, 实践教学, U+, 智慧树, 学习通, 对分易, 学堂在线的数据,
生成课表, 日程表, 作业清单. 在项目根目录运行命令:

```powershell
uv run camp --help
```

## 常用命令

| 场景 | 命令 |
|---|---|
| 首次初始化配置 | `uv run camp init` |
| 个人信息 | `uv run camp profile` |
| 校历 / 周次 | `uv run camp semester` |
| 本周日程 | `uv run camp cal week` |
| 某天日程 | `uv run camp cal day -d 2026-12-17` |
| 未来 N 天 | `uv run camp cal ls -n 14` |
| 加日程(一次性) | `uv run camp cal add 标题 --date 2026-12-17 --time 14:00-17:40 --place X` |
| 加日程(每周) | `uv run camp cal add 标题 --weekday 3 --weeks 1-16 --time 19:00-21:30` |
| 改日程 | `uv run camp cal edit <id> --time/--place/--title/--weeks` |
| 删日程 | `uv run camp cal rm <id>` |
| 停一次课 / 整门暂停 | `uv run camp cal skip <id> --week 16` / `--pause` / `--resume` / `--undo` |
| 导出日程 (任意天数) | `uv run camp cal export --date YYYY-MM-DD --days N` |
| 导出日程 .ics (手机日历) | `uv run camp cal export --date YYYY-MM-DD --days N --ics` |
| 热点实时日程 | `uv run camp hotspot` (HTTP/SSE API + UDP 8767 发现, 供 Android 小组件直连) |
| 安卓桌面小组件 | `android/README.md` (构建 `pwsh -File android\build.ps1 -SdkRoot <sdk>`, 安装 `adb install -r android\build\camp-calendar-debug.apk`) |
| 生成课表 | `uv run camp kb --week 16` 或 `uv run camp kb` (整学期) |
| 作业清单 | `uv run camp hw list` |
| 考试 | `uv run camp exams` |
| 成绩 | `uv run camp scores` |
| 隧道/会话 | `uv run camp net status` |
| 全量刷新 | `uv run camp refresh` |
| 全平台同步 | `uv run camp sync` |
| 启动 AI 答题桥接 | `uv run camp bridge` |
| 智慧树课程/任务发现 | `uv run camp zhs-auto courses` / `uv run camp zhs-auto tasks --course N` |
| 智慧树任务执行 | `uv run camp zhs-auto run --course N --dry-run` (确认后去掉 `--dry-run`) |
| 多平台任务 | `uv run camp task --platform <zhihuishu\|uplus\|chaoxing\|duifene\|xuetangx> courses / tasks --course N / status / run` |
| 实验产物保留 | `uv run camp task --platform <平台> run --course N --keep-artifacts` / `--discard-artifacts` (要求提交代码时自动保留, 不明确时 run 前询问) |
| 平台交互核验 | `uv run camp task verify --all --timeout 600` (每平台弹出科目选择页, 选课后打开具体作业供人工核验) |
| AI 解题用量 | `uv run camp token-stats` |

## 数据位置

所有运行数据默认在项目根目录, 也可以用环境变量 `CAMP_HOME` 指到别的目录:

- `$CAMP_HOME/config/app.json`: 平台 URL, 教务查询参数, 导出目录, 排除课程等
- `$CAMP_HOME/config/semester.json`: 学期与校历, 开学日 / 周数 / 作息 / 节假日
- `$CAMP_HOME/vault/credentials.json`: 学号 / 手机 / 密码 (gitignore, 不在源码里), 也支持 `CAMP_STUDENT_ID` / `CAMP_PHONE` / `CAMP_PASSWORD` 环境变量
- `$CAMP_HOME/data/calendar.json`: 日程事实库, `events[]` 每条有 `id`
- `$CAMP_HOME/data/raw/<平台>/`: 抓包快照和原始响应
- `$CAMP_HOME/data/out/`: 解析后的缓存和导出归档
- `$CAMP_HOME/.auth/<平台>/`: 登录态
- 导出图默认到桌面, 可在 `config/app.json` 的 `exports.dir` 改成相对 `$CAMP_HOME` 的路径
- 实验类任务过程产物默认在 `CAMP_HOME` 同级 `Homeworks/<科目>/<作业名>/`, 可用 `config/app.json` 的 `paths.homework_dir` 修改; 任务要求提交代码或项目工程时自动保留, 不明确时询问用户; 作业文件夹内直接放项目本体, `artifacts/` 放最终提交物, `.camp-task.json` 记录来源任务
- 日程唯一数据源是 `data/calendar.json`, 所有增删改直接写它, 热点服务 SSE 监听文件变更自动推送手机; 没有 Radicale / CalDAV / ICS feed / GitHub Pages / Syncthing / PWA 等旧链路
- 手机端只有一个轻量原生 App `Camp Calendar` (`android/`, 独立仓库 https://github.com/Claude-Kode/camp-calendar, 界面全英文, 默认深色可切浅色): 小组件按日期分组显示 (日期标题行 + 事件行, 无行内删除按钮), 标题栏有 `Light`/`Dark` 主题按钮 + `Voice` + `Sync`, 小组件始终显示从今天起连续 N 天 (默认 7, 主页右上角 `⋮` 菜单里 `Widget Days` 用 7/14 快捷按钮或 `NumberPicker` 滚轮调 7-14 天, 持久化键 `widget_days`), 每天固定显示日期标题行, 空日期显示 `No events`, 节日在日期标题行以异色小字显示, 窗口外不显示, 除按钮外点小组件任意位置 (标题/状态区, 日期标题行含空日期, 列表底部空白区) 都进 App 主页, 事件行仍进编辑面板 (列表内点击统一走 fill-in + 模板经透明 `WidgetClickActivity` 中转, 空白区用按实测高度计算的透明 footer 项覆盖; 禁止给 `widget_list` 直接 `setOnClickPendingIntent`, 否则 vivo 桌面卡加载/移除小组件; 列表项内也不能直接 `setOnClickPendingIntent`); 主页为月历 `CalendarView` + 当日日程卡片 (节日名内置于 `res/raw/holidays.json`, 由 `Holidays.java` 读取; 月历只靠左右滑动切月并带动画, 已去掉左右箭头, 切日期时日程预览淡入上移; 滑到底部继续上滑/点提示条以动画全屏进入 `Time Management` 页, 按开始时间排序的紧凑卡片列表 (无时间轴/刻度), 全屏页左右滑动切上/下一天并带动画, 返回方式为顶部下拉 / 底部继续上滑 / 向下箭头 / 返回键 (列表底部有 `Swipe up to go back` 提示), 右下角 `+` 打开 `New Event` 经 `POST /api/events` 新建日程, 新建/编辑后列表自动重建), 右上角只有小号橙色 `Voice` 和 `⋮` 菜单 (Sync / Switch to Light|Dark / Widget Days / Add Widget; `Add Widget` 普通桌面走系统 pin API, vivo 桌面直接弹应用内手动添加步骤弹窗 + `Go to Home`), 单击条目/卡片弹编辑面板 (含删除); 离线可用 (语音除外): 本地缓存 + outbox 支持离线新增 (负数临时 id, `create` 操作) / 编辑 / 删除, 恢复连接后先回放 outbox (create 上传拿真实 id 替换临时 id) 再拉 `/api/state`, 前台 SSE 服务 `SyncService` 自动刷新; 语音无弹窗: 小组件 `Voice` 点一下由前台 `VoiceService` (microphone) 静默录音并原地变 `Send`, 再点发送, 结果 Toast, 留在桌面不跳 App; App 内 `Voice` 按住说话松开发送并在顶部内联显示结果; App 拉取 `/api/state?days=60`
- `camp hotspot` 提供 `/api/state`, `/api/stream`, `/health`, `POST /api/events` (新建一次性日程), `POST/PATCH/DELETE /api/events/{id}`, `/api/agent/voice`, `/api/agent/chat`; UDP 8767 响应手机 App 的 `CAMP_DISCOVER` 广播 (`camp/hotspot/server.py` + `agent.py`)
- 热点服务由启动项 `camp-hotspot.vbs` 拉起 `data/deploy/hotspot.ps1`, 日志在 `data/deploy/hotspot.log` (含每次 HTTP 访问记录, 可确认手机是否连上)

配置模板在 `examples/`, 不放进代码: `examples/app.json`, `examples/semester.json`, `examples/credentials.json`.
`camp init` 会把模板复制到本机配置目录, 已存在的文件不覆盖.

## 代码分层

```
camp/
  cli.py           所有子命令入口
  config.py        ROOT / CAMP_HOME / 各类目录常量
  settings.py      config/app.json 读取与兜底 (examples/app.json)
  credentials.py   vault/credentials.json 与环境变量
  registry.py      平台登记表 (分组 / 登录策略 / 能力)
  access/          访问控制层: net.py 隧道, login/ 各平台登录态, devtools/probe 抓包探测
  adapters/        平台适配层: jwxt / sjjx / uplus / zhihuishu / chaoxing / duifene / xuetangx
  data/            本地数据层: agenda.py 日程事实, semester.py 校历
  processing/      业务编排: sync.py 全平台同步, homework.py 跨平台作业汇总
  output/          产出层: grid.py 课表渲染, exporter.py 导出, ical.py .ics 生成, mail.py 邮件
  hotspot/         热点日程服务: stdlib HTTP + SSE + UDP 发现 (:8767) + 日程 CRUD + agent.py (DeepSeek ASR /v1/tools/asr + deepseek-flash 工具调用, /api/agent/voice|chat)
android/           轻量原生 Android 小组件 App (纯 Java, 无 Gradle, aapt2/javac/d8/apksigner 手动构建, 见 android/README.md); 按日期分组可滚动列表小组件、英文界面、默认深色+浅色主题切换 (Theme.java)、本地缓存+outbox 离线编辑、UDP 发现、SSE 前台服务自动刷新、语音按钮
  solve/           AI 解题子系统: cache/validator/normalizer/bridge/usage/ocr
  task/            平台无关任务层: contracts/registry/store/selection/scheduler/artifacts/runner/verify
  adapters/<platform>/task_adapter.py 各平台深层任务适配器 (zhihuishu/uplus/chaoxing/duifene/xuetangx)
  execute/zhihuishu/ 智慧树深层执行: adapter, exam_control/plan/batch/live, homework_live, ai_eval_live, runner (兼容 shim)
.opencode/agents/exam-answer.md  最小答题 agent (隔离上下文)
integrations/userscripts/        油猴脚本
```

## 规则

- 写日程一律用 `camp cal ...` 命令, 不要直接改 `calendar.json` (保证 id 和格式)
- 读日程可直接读 `data/calendar.json` 或 `camp cal week`
- 作业只能抓题/讲思路/检查, 不代写不代交; `hw submit --yes` 必须用户明确确认
- 智慧树深层任务用 `zhs-auto` 或 `camp task --platform zhihuishu`: 先 `--dry-run` 给用户确认, 真正执行/提交前需用户同意; 需要先启动 `camp bridge`
- 其它平台的深层执行尚未接入, `camp task --platform <p> courses/tasks/verify` 可用; `verify` 会打开有头浏览器供人工核验, 不做任何提交
- 登录遇到滑块/扫码/验证码, 脚本只填表单, 人机校验由用户完成
- 采集只做采集, 不调 LLM; 查询只读本地缓存
- 路径一律相对项目根目录或 `CAMP_HOME`, 不在代码里写死绝对路径, 平台地址, 账号密码
- 排除名单在 `config/app.json` 的 `exclude_courses` (教务课表与课表渲染共用)

## 触发

- 固定查询: 桌面 bat 或定时任务, 0 token
- 口头增删改查: OpenCode 聊天, 由 `camp` skill / `/camp` 路由到上面命令
