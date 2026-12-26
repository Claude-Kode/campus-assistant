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

## 当前进度 (2026-12-26 保存点)

已完成并验证:
- `POST /api/events/{id}` 已用手机 EditActivity 实测保存标题 (还原子 PC 端), 服务端日志 `[http] 192.168.175.105 "POST /api/events/34 HTTP/1.1" 200`
- 小组件已通过 vivo 桌面 `More kits -> 沟通日程 -> Add kit` 添加到桌面新页, 显示正常
- 编辑弹窗自动聚焦光标和键盘已截图确认
- 点击条目编辑/保存流程已跑通; 手机侧点击 `删除` 按钮的完整验证还未完成 (临时测试事件已清理)

待做:
- 小组件高度调大/支持显示更多条日程 (目前只显示 2 条, 可在 build 后调 targetCellHeight/minHeight 或用 ListView 改造)
- 离线本地缓存 + outbox 队列 + 点刷新/恢复连接双向同步 (UUID, rev, 删除墓碑)
- SSE 后台自动刷新小组件
- 语音按钮录音上传 + 电脑端 ASR/DeepSeek Agent
- 服务端 token 鉴权和上云部署
