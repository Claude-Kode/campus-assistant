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

待做:
- 语音按钮: 小组件加麦克风 -> 透明悬浮 Activity 录音 -> 上传 `/api/agent/voice` -> 电脑端语音识别 + DeepSeek Agent 直接增删改 (AI 删除不做多轮确认) -> 返回文字并 SSE 刷新小组件
- 语音识别方案待定: 用户提到用 `目前 OpenClaw 的语音输入` (具体入口/API 待确认)
- 服务端 token 鉴权、服务器部署 (Docker/Caddy HTTPS)
- 关闭/卸载旧 KashCal / Syncthing-Fork / Notes Widget 等手机冗余 (可选)
