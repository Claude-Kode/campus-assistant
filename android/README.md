# 沟通日程 Android 小组件

轻量原生 App + 桌面小组件, 源码在 `android/app`. 手机端不内置 AI/ASR, 只通过热点 HTTP 连接电脑的 `camp hotspot` 服务.

## 当前功能

- 桌面小组件显示接下来日程 (今日/后续日期, 时间/标题/地点/备注)
- 单击某条日程 -> 弹出悬浮编辑面板 (标题/时间/地点/备注), 输入框自动聚焦并弹出光标和键盘, 可保存或删除
- 每条日程右侧 `删除` 按钮: 在小组件上直接点按即可删除
- 小组件右上角 `刷新` 按钮: 重新发现服务器并拉取最新日程
- UDP 自动发现: 向 8767 广播 `CAMP_DISCOVER`, 电脑回复当前 IP/端口, 热点 IP 变化或 `.local` 不可解析时不用手动改地址
- App 主界面: 显示服务器地址/上次同步时间/日程列表, 可 `立即同步` 和 `添加桌面小组件`

## 构建

需要 Android SDK 的 `platforms;android-34` 和 `build-tools;34.0.0`, 以及 JDK 11+.

```powershell
pwsh -File android\build.ps1 -SdkRoot C:\path\to\android-sdk
adb install -r android\build\camp-calendar-debug.apk
```

构建产物在 `android\build\camp-calendar-debug.apk`, debug keystore 固定在 `android\debug.keystore` (已 gitignore).

## 服务端接口 (camp hotspot, 默认 8766)

- `GET /api/state?days=14` 日程快照
- `GET /api/stream` SSE 推送
- `POST /api/events/{id}` 或 `PATCH /api/events/{id}` 更新字段 (title/time/start/end/place/teacher/note/date), 安卓 HttpURLConnection 不支持 PATCH 所以用 POST
- `DELETE /api/events/{id}` 删除日程
- `GET /feed.ics` 动态生成 iCalendar
- UDP 8767: 收到 `CAMP_DISCOVER` 回复 `{"ok":true,"ip":...,"port":...}`

## 当前进度 (2026-12-27 下午保存点)

已完成并验证:
- 编辑/删除: 点条目弹编辑面板 (光标+键盘自动弹出), 保存/删除走 `POST/DELETE /api/events/{id}`, 小组件每条右侧可直接点 `删除`
- 热点换网段后 UDP 发现自动切到新 IP (`192.168.175.187` -> `192.168.58.187`), 无需手动改地址
- 小组件尺寸 5x4, 一次显示 5 条日程; `刷新` 按钮可用
- 离线编辑 + 刷新同步:
  - 本地缓存 + SharedPreferences outbox (`update`/`delete` 操作队列)
  - 电脑服务停掉时编辑/删除: 本地立即生效, 小组件标题显示 `待同步 N 条`, Toast 提示 `已离线保存/删除, 点刷新同步`
  - 恢复服务后点 `刷新`: 依次回放 `DELETE /api/events/40` 和 `POST /api/events/38`, 拉取 `/api/state`, 电脑端和小组件一致, `待同步` 清空
- SSE 实时自动刷新:
  - 新增前台服务 `SyncService` (常驻通知 `沟通日程 - 实时同步已连接`), 连 `/api/stream`
  - 电脑 `camp cal add/rm` 后手机小组件 1-3 秒内自动出现/消失, 不用碰手机
  - 断线 3 秒重连, 重新 UDP 发现电脑
- 临时测试事件已清理; debug keystore 固定为 `android/debug.keystore`, 后续 `adb install -r` 可直接覆盖安装 (vivo 会弹 `Continue installing` 需点一下或 adb 自动点)

## 语音 + AI (2026-12-27 追加)

- 小组件标题栏新增橙色 `语音` 按钮 -> 弹出 `VoiceActivity` (悬浮 Dialog):
  - 自动开始用 `AudioRecord` 录音 (16kHz mono 16-bit PCM, WAV), 状态提示 `正在听...`, 按钮 `停止并发送`
  - 停止后把 WAV 原始字节 POST 到电脑 `/api/agent/voice`; 手机端不做任何识别/LLM
  - 电脑端 `camp/hotspot/agent.py`:
    1. 调 DeepSeek 语音识别 `https://api.deepseek.com/v1/tools/asr` (与 OpenCode voice-input 插件同一接口/同一个 `DEEPSEEK_API_KEY`, 该变量是用户级环境变量)
    2. 用 `deepseek-flash` 做工具调用 (`list_events` / `add_event` / `update_event` / `delete_event`)
    3. 删除直接执行, 不做多轮确认; 相对日期由模型按电脑当前日期换算
    4. 修改会写 `calendar.json` + Radicale, 再经 SSE 让手机小组件刷新
  - 手机拿到 `{transcript, reply, actions}` 后显示 `你说: ...` 和 AI 确认文本, 点 `完成` 关闭
- 另提供 `POST /api/agent/chat` JSON `{"text": "..."}` 方便调试/以后 QQ bot 复用
- 实测:
  - 文本: `明天下午三点添加一个开会` -> `add_event(2026-12-28 15:00 开会)`; `删掉明天下午三点的开会` -> `delete_event(id)` 直接删除
  - 语音: 合成 WAV 调 `/api/agent/voice` -> 识别 `后天上午十点, 添加一个语音测试。` -> 添加 `2026-12-29 10:00 语音测试`
  - 手机实测: 点小组件 `语音` 按钮, 手机麦克风录到 3-4 秒环境声 + 电脑播放的 TTS, 识别文本含大量闲聊仍正确提取命令并添加日程, 弹窗显示 `你说: ...` 和 `已添加: 2026-12-29(周二) 10:00「语音测试」。`; 测试事件已清理

待做:
- 服务端 token 鉴权、服务器部署 (Docker/Caddy HTTPS)
- 关闭/卸载旧 KashCal / Syncthing-Fork / Notes Widget 等手机冗余 (可选)
