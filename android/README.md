# 沟通日程 Android 小组件

轻量原生 App + 桌面小组件, 源码在 `android/app`. 手机端不内置 AI/ASR, 只通过热点 HTTP 连接电脑的 `camp hotspot` 服务.

## 当前功能

- 桌面小组件 (5x4 可调大小, 内部可上下滚动) 按日期分组显示日程:
  - 日期标题行: `今天 · 12/27 周日`, `12/29 周二` 等, 右侧显示当天事件数; 空日期跳过, 今天没日程显示 `今天无日程`
  - 事件行: 左侧时间 (`10:00-11:40`), 右侧标题 + 地点/老师/备注; 不再每条重复日期, 不再有行内删除按钮
  - 标题栏: `校园日程` + 同步状态/待同步条数 + 橙色 `语音` 按钮 + `刷新` 按钮
- 单击某条日程 -> 弹出悬浮编辑面板 (标题/时间/地点/备注), 输入框自动聚焦并弹出光标和键盘; 面板里可 `保存` 或 `删除` (删除不做额外确认)
- 离线编辑 + 刷新同步:
  - 本地缓存 + SharedPreferences outbox (`update` / `delete` 操作队列)
  - 电脑服务停掉时编辑/删除: 本地立即生效, 标题栏显示橙色 `待同步 N 条`, Toast 提示 `已离线保存/删除, 点刷新同步`
  - 点 `刷新` 或恢复服务后: 依次回放 outbox 请求 (`POST /api/events/{id}`, `DELETE /api/events/{id}`), 再拉取 `/api/state`, 清空待同步
- SSE 自动刷新: 前台服务 `SyncService` 连 `/api/stream`, 电脑改日程后 1-3 秒内自动刷新小组件; 断线 3 秒重连
- UDP 自动发现: 向 8767 广播 `CAMP_DISCOVER`, 电脑回复当前 IP/端口; 热点换网段后自动切换, 不用手动改地址
- 语音 + AI:
  - 点小组件橙色 `语音` 按钮 -> 悬浮 `VoiceActivity` 自动用 `AudioRecord` 录音 (16kHz mono 16-bit PCM WAV), 点 `停止并发送`
  - 手机只把 WAV 原始字节 POST 到电脑 `/api/agent/voice`, 不做识别/LLM
  - 电脑端 `camp/hotspot/agent.py`: DeepSeek ASR `https://api.deepseek.com/v1/tools/asr` (与 OpenCode voice-input 同一接口/同一个用户级环境变量 `DEEPSEEK_API_KEY`) -> `deepseek-flash` 工具调用 (`list_events` / `add_event` / `update_event` / `delete_event`) -> 直接写 `data/calendar.json`; 删除不二次确认
  - 手机显示 `你说: ...` 和 AI 确认文本, 点 `完成` 关闭; 小组件自动刷新
- App 主界面: 显示服务器地址/上次同步时间/待同步条数/日程摘要, 可 `立即同步` 和 `添加桌面小组件`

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

- `GET /api/state?days=14` 日程快照
- `GET /api/stream` SSE 推送
- `POST /api/events/{id}` 或 `PATCH /api/events/{id}` 更新字段 (title/time/start/end/place/teacher/note/date)
- `DELETE /api/events/{id}` 删除日程
- `POST /api/agent/voice` raw WAV -> `{transcript, reply, actions}`
- `POST /api/agent/chat` JSON `{"text": "..."}`
- `GET /health`
- UDP 8767: 收到 `CAMP_DISCOVER` 回复 `{"ok":true,"ip":...,"port":8766}`

## 当前状态 (2026-12-27)

- 按日期分组可滚动小组件已完成并通过 ADB 截图确认; 单击条目正确打开编辑面板
- 旧的 KashCal / Syncthing-Fork / Notes Widget 已从手机卸载; 电脑端 Radicale / CalDAV / ICS feed / PWA / PWA 静态文件 / sync-loop 启动项与数据目录已删除
- 保留 `camp-hotspot.vbs` 开机自启; 电脑端只保留 `camp hotspot` (HTTP/SSE/Agent + UDP 发现) 和 Android App 通信
- 待做: 服务端 token 鉴权、上云部署 (Docker/Caddy HTTPS)
