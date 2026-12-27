# Camp Calendar Android 小组件

轻量原生 App + 桌面小组件, 源码在 `android/app`. 手机端不内置 AI/ASR, 只通过热点 HTTP 连接电脑的 `camp hotspot` 服务. 应用名 `Camp Calendar`, 界面文案全部为英文.

## 当前功能

- 主题: 默认深色 (石墨灰底 + 暖琥珀时间/强调色), 可切换浅色并持久化 (`SharedPreferences` 的 `theme` = `dark` / `light`):
  - 小组件标题栏右侧 `Light` / `Dark` 按钮: 点击发 `ACTION_TOGGLE_THEME` 广播立即切换 (按钮文案表示点击后切到的模式), 不触发网络同步
  - App 主页右上角 `⋮` 菜单里的 `Switch to Light` / `Switch to Dark`: 切换后重建界面并刷新小组件
  - 小组件、编辑弹窗、主页和状态栏整体跟随主题
- 桌面小组件 (5x4 可调大小, 内部可上下滚动) 按日期分组显示日程:
  - 标题栏左列: `Camp Calendar` + 同步状态 (`Synced 14:05` / `Not connected` / `2 pending`); 右侧: `Light`|`Dark`, `Voice`, `Sync`
  - 日期标题行: `Today · 12/27 Sun`, `12/29 Tue` 等 (星期由日期本地换算成英文缩写), 右侧显示 `1 event` / `2 events` 或 `No events`
  - 事件行: 左侧时间 (`10:00-11:40`), 右侧标题 + 地点/老师/备注; 无行内删除按钮
  - 显示窗口: 从今天起连续 N 天 (默认 7 天, 即 today ~ today+6; 可在 App 里设为 7-14 天), 窗口内每一天都固定显示日期标题行, 没有日程的日期显示 `No events`, 更远的日程/节日不在小组件显示 (主页日历不受影响)
  - 节日提醒: 日期标题行里用异色小字 (`#FFB454` 深色 / `#D9480F` 浅色) 显示节日名 (如 `1/1 Fri 元旦`), 即使当天没有日程也会显示
  - 小组件天数设置: App 主页右上角 `⋮` 菜单 -> `Widget Days: N` -> `Widget Days` 弹窗, 提供 `7 days`/`14 days` 快捷按钮和 `NumberPicker` 滚轮 (7-14 天), `Save` 后立即刷新小组件并持久化 (`SharedPreferences` 的 `widget_days`, 默认 7)
  - 点标题/同步状态区或空白区 -> 进入 App 主页 (`MainActivity`); 事件行仍进入编辑面板, 各按钮仍各司其职
- App 内日历 (主页 `MainActivity`, 已重新设计):
  - 自定义 `CalendarView` 月历: 周一开始的 7x6 网格, 周末和节日用强调色, 节日名显示在日期格子里, 有日程的日期下方显示圆点 (最多 3 个), 今天为实心圆, 选中日期有高亮底
  - 月份切换: 在月历上左右滑动 (或点 `‹` / `›`) 切换月份, 带滑动+淡入淡出过渡动画; 点 `Today` 回到今天; 点某天在下方以淡入上移动画显示该日活动预览/日程卡片, 点卡片进入编辑面板
  - 全屏时间管理: 在日历页滑到底部继续上滑 (或点底部 `Swipe up for Time Management` 提示条) 会以 "日历页缩小淡出 + 时间管理页从底部滑入" 的动画全屏进入 `Time Management`; 顶部有向下箭头返回, 在时间管理页顶部下滑也可收起 (反向动画)
  - 时间管理页: 左侧整点刻度 (08:00-22:00, 按当天最早/最晚日程自动扩展) + 横向分隔线 + 今天当前时间指示线 (强调色圆点+横线); 日程按开始/结束时间定位成块状卡片 (最小 52dp, 短日程自动隐藏地点行), 进入时卡片逐个淡入上移; 右下角橙色渐变 `+` 悬浮按钮新建日程
  - 新建日程: 点 `+` 打开 `New Event` 面板 (日期固定为当前选中日期, 标题/时间/地点/备注, 无 Delete 按钮), `Save` 调用 `POST /api/events` 直接写入电脑端 `calendar.json`, 成功后 `Api.sync` 刷新缓存并自动更新日历圆点、时间管理块和小组件; 新建/修改/删除后时间管理页保持全屏并实时重建
  - 视觉重做 (深/浅两套): 屏幕和卡片使用柔和渐变 + 阴影; 顶部为橙色日历徽标 + `Camp Calendar` + 状态行 (`● Synced HH:mm`, 绿点/琥珀点/灰点), 右上角只保留带麦克风图标的橙色渐变 `Voice` 胶囊和圆形 `⋮` 按钮
  - 月历卡片: 左上大号月份 + 字距拉开的年份, 圆形图标箭头和带底色的 `Today`; 选中日期为实心强调色圆角块 (深色文字), 今天为强调色描边圆环, 周末/节日用强调色, 节日小字与日程圆点在选中格内自动反色
  - 选中日期区: 左侧大号日期数字 (`27`) + 星期/月份两行, 右侧节日胶囊标签; 下方日程为渐变圆角卡片 (强调色竖条 + 时间/标题/地点 + 右侧箭头), 空日期显示同款空状态卡片
  - `⋮` 菜单是自定义 `PopupWindow` (`popup_menu.xml`): 圆角卡片 + 强调色矢量图标 + 分隔线, 包含 `Sync` / `Switch to Light`|`Switch to Dark` / `Widget Days: N` / `Add Widget`, 不再使用系统默认灰色菜单
  - `Widget Days` 弹窗: 顶部 `7 days` / `14 days` 分段选择 (选中项高亮, 随滚轮联动) + 圆角卡片内的 `NumberPicker` 滚轮
  - App 内语音: 按住橙色 `Voice` 说话 (按钮变淡, 顶部出现内联提示条 `Listening... release Voice to send`), 松开即上传; 识别/思考时提示条显示 `Recognizing and thinking...`, 完成后同一条内联区域显示 `You said: ...` 和 AI 回复, 点提示条可收起; 没有任何语音弹窗, 也不会跳转
  - 内置节日表 `res/raw/holidays.json`: `fixed` 为每年固定公历节日 (`MM-DD`), `dates` 为逐年农历节日/清明/冬至/母亲节/父亲节 (`YYYY-MM-DD`, 当前覆盖 2026-2029), 由 `Holidays.java` 读取, 离线可用; 后续年份直接往 JSON 里增补即可
  - App 拉取 `/api/state?days=60` (服务端上限 60 天), 主页日历圆点和日程卡片使用完整 60 天缓存; 小组件读取同一份缓存但只渲染前 `Api.widgetDays()` 天 (7-14)
- 单击某条日程 -> 弹出悬浮 `Edit Event` 编辑面板 (Title / Time / Place / Note, 聚焦输入框强调色描边), 输入框自动聚焦并弹出光标和键盘; 可 `Save` 或 `Delete` (删除不做额外确认), 右上角 `✕` 关闭
- 离线编辑 + 刷新同步:
  - 本地缓存 + SharedPreferences outbox (`update` / `delete` 操作队列)
  - 电脑服务停掉时编辑/删除: 本地立即生效, 标题栏显示橙色 `N pending`, Toast 提示 `Saved offline, tap Sync to upload` / `Deleted offline, tap Sync to upload`
  - 点 `Sync` 或恢复服务后: 依次回放 outbox 请求 (`POST /api/events/{id}`, `DELETE /api/events/{id}`), 再拉取 `/api/state`, 清空待同步
- SSE 自动刷新: 前台服务 `SyncService` 连 `/api/stream`, 电脑改日程后 1-3 秒内自动刷新小组件; 断线 3 秒重连
- UDP 自动发现: 向 8767 广播 `CAMP_DISCOVER`, 电脑回复当前 IP/端口; 热点换网段后自动切换, 不用手动改地址
- 语音 + AI (全部无弹窗, 不跳 App 页面; 旧的 `VoiceActivity` 悬浮弹窗已删除):
  - 小组件 `Voice` 按钮: 点一下开始静默录音 (`VoiceService` 前台服务, `foregroundServiceType="microphone"`, 通知渠道 `Voice input`), 小组件按钮原地变成 `Send`, 状态行显示 `Listening...`, 界面停留在桌面不跳 App; 再点 `Send` 停止并上传, 状态行显示 `Thinking...` 且按钮变 `Wait`; 完成后恢复 `Voice`, 结果用 Toast 显示 (`You said: ...` + AI 回复), 小组件自动刷新; 录音满 60 秒自动停止并发送, 少于 0.25 秒提示 `Recording too short`
  - 说明: Android 桌面小组件的 `RemoteViews` 只能收到点击 (抬起) 事件, 无法监听按下/松开, 所以小组件用 `Voice` -> `Send` 两次点击替代按住说话, 从而做到零弹窗, 不切界面
  - App 内 `Voice` 按钮: 按住说话, 松开即发送 (详情见上)
  - 手机只把 WAV (16kHz mono 16-bit PCM) POST 到电脑 `/api/agent/voice`, 不做识别/LLM
  - 电脑端 `camp/hotspot/agent.py`: DeepSeek ASR `https://api.deepseek.com/v1/tools/asr` (与 OpenCode voice-input 同一接口/同一个用户级环境变量 `DEEPSEEK_API_KEY`) -> `deepseek-flash` 工具调用 (`list_events` / `add_event` / `update_event` / `delete_event`) -> 直接写 `data/calendar.json`; 删除不二次确认; AI 回复仍为中文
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
- `POST /api/events` 新建一次性日程: JSON `{"title","date":"YYYY-MM-DD","time":"HH:MM-HH:MM","place","note"}`
- `POST /api/events/{id}` 或 `PATCH /api/events/{id}` 更新字段 (title/time/start/end/place/teacher/note/date)
- `DELETE /api/events/{id}` 删除日程
- `POST /api/agent/voice` raw WAV -> `{transcript, reply, actions}`
- `POST /api/agent/chat` JSON `{"text": "..."}`
- `GET /health`
- UDP 8767: 收到 `CAMP_DISCOVER` 回复 `{"ok":true,"ip":...,"port":8766}`

## 当前状态 (2026-12-27)

- 按日期分组可滚动小组件已完成并通过 ADB 截图确认; 单击条目正确打开编辑面板
- 已改为英文界面 `Camp Calendar`, 默认深色 (石墨灰 + 暖琥珀), 小组件与主页均可一键切换浅色并持久化
- App 主页已重做为月历 + 当日日程卡片 + 顶部状态栏, 右上角只留小号 `Voice` 和 `⋮` 菜单, 采用渐变背景/卡片、品牌徽标、图标化的自定义弹出菜单和重绘的月历日期格; 深/浅主题均已在真机截图确认
- 语音已去掉悬浮弹窗: 小组件为 `Voice` -> `Send` 原地静默录音 (前台 `VoiceService`), App 内为按住 `Voice` 松开发送 + 内联结果条, 均已真机验证
- 节日表已内置: 月历格子显示节日名, 选中日期显示节日标签, 小组件固定显示最近 N 天 (默认 7, 可设 7-14, 空日期也保留日期行并显示 `No events`) 并在日期标题行显示异色节日小字; 深/浅主题和 Widget Days 滚轮弹窗均已在真机截图确认
- 旧的 KashCal / Syncthing-Fork / Notes Widget 已从手机卸载; 电脑端 Radicale / CalDAV / ICS feed / PWA / PWA 静态文件 / sync-loop 启动项与数据目录已删除
- 保留 `camp-hotspot.vbs` 开机自启; 电脑端只保留 `camp hotspot` (HTTP/SSE/Agent + UDP 发现) 和 Android App 通信
- 待做: 服务端 token 鉴权、上云部署 (Docker/Caddy HTTPS)
