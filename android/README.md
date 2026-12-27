# Camp Calendar Android 小组件

轻量原生 App + 桌面小组件, 源码在 `android/app`. 手机端不内置 AI/ASR, 只通过热点 HTTP 连接电脑的 `camp hotspot` 服务. 应用名 `Camp Calendar`, 界面文案全部为英文.

## 当前功能

- 主题: 默认深色 (石墨灰底 + 暖琥珀时间/强调色), 可切换浅色并持久化 (`SharedPreferences` 的 `theme` = `dark` / `light`):
  - 小组件标题栏右侧 `Light` / `Dark` 按钮: 点击发 `ACTION_TOGGLE_THEME` 广播立即切换 (按钮文案表示点击后切到的模式), 不触发网络同步
  - App 主页 `Switch to Light` / `Switch to Dark` 按钮: 切换后重建界面并刷新小组件
  - 小组件、编辑弹窗、语音弹窗、主页和状态栏整体跟随主题
- 桌面小组件 (5x4 可调大小, 内部可上下滚动) 按日期分组显示日程:
  - 标题栏左列: `Camp Calendar` + 同步状态 (`Synced 14:05` / `Not connected` / `2 pending`); 右侧: `Light`|`Dark`, `Voice`, `Sync`
  - 日期标题行: `Today · 12/27 Sun`, `12/29 Tue` 等 (星期由日期本地换算成英文缩写), 右侧显示 `1 event` / `2 events`; 空日期跳过, 今天没日程显示 `Today · ... · No events`
  - 事件行: 左侧时间 (`10:00-11:40`), 右侧标题 + 地点/老师/备注; 无行内删除按钮
  - 显示窗口: 从今天起连续 N 天 (默认 7 天, 即 today ~ today+6; 可在 App 里设为 7-14 天), 窗口内每一天都固定显示日期标题行, 没有日程的日期显示 `No events`, 更远的日程/节日不在小组件显示 (主页日历不受影响)
  - 节日提醒: 日期标题行里用异色小字 (`#FFB454` 深色 / `#D9480F` 浅色) 显示节日名 (如 `1/1 Fri 元旦`), 即使当天没有日程也会显示
  - 小组件天数设置: App 主页底部 `Widget Days: N` 胶囊按钮 -> `Widget Days` 弹窗, 提供 `7 days`/`14 days` 快捷按钮和 `NumberPicker` 滚轮 (7-14 天), `Save` 后立即刷新小组件并持久化 (`SharedPreferences` 的 `widget_days`, 默认 7)
  - 点标题/同步状态区或空白区 -> 进入 App 主页 (`MainActivity`); 事件行仍进入编辑面板, 各按钮仍各司其职
- App 内日历 (主页 `MainActivity`, 已重新设计):
  - 自定义 `CalendarView` 月历: 周一开始的 7x6 网格, 周末和节日用强调色, 节日名显示在日期格子里, 有日程的日期下方显示圆点 (最多 3 个), 今天为实心圆, 选中日期有高亮底
  - 月份切换 `‹` / `›` 和 `Today` 按钮; 点某天在下方显示该日节日标签和日程卡片, 点卡片进入编辑面板
  - 顶部显示同步状态 (绿色 `Synced HH:mm · host`, 离线灰色, 待同步琥珀色), 右上角 `Light`/`Dark` 和 `Sync` 胶囊按钮; 底部保留 `Add Widget`
  - 内置节日表 `res/raw/holidays.json`: `fixed` 为每年固定公历节日 (`MM-DD`), `dates` 为逐年农历节日/清明/冬至/母亲节/父亲节 (`YYYY-MM-DD`, 当前覆盖 2026-2029), 由 `Holidays.java` 读取, 离线可用; 后续年份直接往 JSON 里增补即可
  - App 拉取 `/api/state?days=60` (服务端上限 60 天), 主页日历圆点和日程卡片使用完整 60 天缓存; 小组件读取同一份缓存但只渲染前 `Api.widgetDays()` 天 (7-14)
- 单击某条日程 -> 弹出悬浮 `Edit Event` 编辑面板 (Title / Time / Place / Note, 聚焦输入框强调色描边), 输入框自动聚焦并弹出光标和键盘; 可 `Save` 或 `Delete` (删除不做额外确认), 右上角 `✕` 关闭
- 离线编辑 + 刷新同步:
  - 本地缓存 + SharedPreferences outbox (`update` / `delete` 操作队列)
  - 电脑服务停掉时编辑/删除: 本地立即生效, 标题栏显示橙色 `N pending`, Toast 提示 `Saved offline, tap Sync to upload` / `Deleted offline, tap Sync to upload`
  - 点 `Sync` 或恢复服务后: 依次回放 outbox 请求 (`POST /api/events/{id}`, `DELETE /api/events/{id}`), 再拉取 `/api/state`, 清空待同步
- SSE 自动刷新: 前台服务 `SyncService` 连 `/api/stream`, 电脑改日程后 1-3 秒内自动刷新小组件; 断线 3 秒重连
- UDP 自动发现: 向 8767 广播 `CAMP_DISCOVER`, 电脑回复当前 IP/端口; 热点换网段后自动切换, 不用手动改地址
- 语音 + AI:
  - 点小组件橙色 `Voice` 按钮 -> 悬浮面板自动用 `AudioRecord` 录音 (16kHz mono 16-bit PCM WAV), 点 `Stop & Send`
  - 语音面板为 `AI` 橙色徽标 + `Voice Assistant` 标题, 手机只把 WAV 原始字节 POST 到电脑 `/api/agent/voice`, 不做识别/LLM
  - 电脑端 `camp/hotspot/agent.py`: DeepSeek ASR `https://api.deepseek.com/v1/tools/asr` (与 OpenCode voice-input 同一接口/同一个用户级环境变量 `DEEPSEEK_API_KEY`) -> `deepseek-flash` 工具调用 (`list_events` / `add_event` / `update_event` / `delete_event`) -> 直接写 `data/calendar.json`; 删除不二次确认
  - 手机显示 `You said: ...` 和 AI 回复文本 (AI 回复仍为中文), 点 `Done` 关闭; 小组件自动刷新
- App 主页: `Camp Calendar` 标题, 显示 Server / Last sync / 待同步条数 / 日程摘要, 提供 `Sync Now`, `Add Widget`, `Switch to Light` / `Switch to Dark`
- 日程内容 (标题/地点/备注) 和电脑端 AI 回复保持原样, 不翻译

## 构建

需要 Android SDK 的 `platforms;android-34` 和 `build-tools;34.0.0`, 以及 JDK 11+.

```powershell
pwsh -File android\build.ps1 -SdkRoot C:\path\to\android-sdk
adb install -r android\build\camp-calendar-debug.apk
# vivo 会弹 Continue installing, 可 adb shell input tap 点一下; 首次安装后授予麦克风:
adb shell pm grant com.camp.calendar android.permission.RECORD_AUDIO
```

构建产物在 `android\build\camp-calendar-debug.apk`, debug keystore 固定在 `android\debug.keystore` (已 gitignore).

## 服务端接口 (camp hotspot, 默认 8766)

- `GET /api/state?days=60` 日程快照 (服务端支持最多 60 天)
- `GET /api/stream` SSE 推送
- `POST /api/events/{id}` 或 `PATCH /api/events/{id}` 更新字段 (title/time/start/end/place/teacher/note/date)
- `DELETE /api/events/{id}` 删除日程
- `POST /api/agent/voice` raw WAV -> `{transcript, reply, actions}`
- `POST /api/agent/chat` JSON `{"text": "..."}`
- `GET /health`
- UDP 8767: 收到 `CAMP_DISCOVER` 回复 `{"ok":true,"ip":...,"port":8766}`

## 当前状态 (2026-12-27)

- 按日期分组可滚动小组件已完成并通过 ADB 截图确认; 单击条目正确打开编辑面板
- 已改为英文界面 `Camp Calendar`, 默认深色 (石墨灰 + 暖琥珀), 小组件与主页均可一键切换浅色并持久化
- App 主页已重做为月历 + 当日日程卡片 + 顶部状态栏; 编辑面板和语音面板同步重新设计
- 节日表已内置: 月历格子显示节日名, 选中日期显示节日标签, 小组件固定显示最近 N 天 (默认 7, 可设 7-14, 空日期也保留日期行并显示 `No events`) 并在日期标题行显示异色节日小字; 深/浅主题和 Widget Days 滚轮弹窗均已在真机截图确认
- 旧的 KashCal / Syncthing-Fork / Notes Widget 已从手机卸载; 电脑端 Radicale / CalDAV / ICS feed / PWA / PWA 静态文件 / sync-loop 启动项与数据目录已删除
- 保留 `camp-hotspot.vbs` 开机自启; 电脑端只保留 `camp hotspot` (HTTP/SSE/Agent + UDP 发现) 和 Android App 通信
- 待做: 服务端 token 鉴权、上云部署 (Docker/Caddy HTTPS)
