# 自动答题改造说明 - 题库替换为 opencode AI

## 1. 改造内容

原来的 `getAnswer` 直接 POST 题库 `https://search.tikuhai.com/api/open/v1/search/exact`, 现在改为 POST 本地桥接服务 `http://127.0.0.1:8765/answer`, 由桥接服务调用本机 `opencode run` 让 AI 作答, 再把结果包装成原题库接口的响应格式, 后续 `getAnswerValues` / `fillQuestion` 等逻辑完全不用改.

涉及文件:

| 文件 | 说明 |
|------|------|
| `campus\opencode_ai_bridge.py` | 本地 AI 答题桥接服务 (Python 标准库, 无额外依赖) |
| `campus\启动AI答题桥接.bat` | 双击启动桥接服务 |
| `campus\campus_agent_bridge.py` | 与 campus-agent 联动的基础适配层, 解析登录态路径, URL, 日程并调用网络命令 |
| `campus\question_normalizer.py` | 题干和选项 HTML 清洗, 题型映射, 图片占位符提取 |
| `campus\answer_cache.py` | 内容哈希答案缓存和图片本地缓存 |
| `campus\answer_validator.py` | 答案解析, 本地修复和结构校验 |
| `campus\token_usage.py` | opencode 事件用量解析与 token 统计 |
| `campus\image_ocr.py` / `ocr_worker.py` | 可选本地 OCR 缓存与子进程入口, 默认关闭 |
| `campus\zhs_exam_plan.py` | 原始题目 JSON -> 调桥接批量生成统一答案计划 |
| `campus\zhs_exam_batch.py` | 读取统一计划, 支持选择题和文本题混合执行, 保存校验与断点续跑 |
| `campus\.opencode\agents\exam-answer.md` | 最小答题 agent, 限制权限且只保留简短答题提示, 降低固定 token 开销 |
| `campus\自动答题逻辑-提取.js` | 提取版逻辑已改为默认走 AI, 原题库实现保留为 `getAnswerFromTiku` |
| `campus\网课小助手-0.2.9-AI答题.user.js` | 基于原脚本 0.2.9 生成的 AI 版油猴脚本, 可直接导入 Tampermonkey |
| 原 0.2.9 `.txt` | 未修改 |

## 2. 启动和使用

1. 启动桥接服务 (保持窗口开启):

   ```powershell
   cd campus
   python opencode_ai_bridge.py
   ```

   或者直接双击 `启动AI答题桥接.bat`. 看到 `监听 http://127.0.0.1:8765` 即成功.

2. 浏览器访问 http://127.0.0.1:8765/health 应返回:

   ```json
   {"ok": true, "model": "deepseek/deepseek-flash", "command": "..."}
   ```

3. 把 `网课小助手-0.2.9-AI答题.user.js` 导入 Tampermonkey (或替换原来的脚本内容). 它比原脚本多声明了:

   ```js
   // @connect      127.0.0.1
   // @connect      localhost
   ```

4. 打开超星 / 智慧树答题页, 脚本会自动把每道题发给本地桥接服务并填写 AI 给出的答案.

## 3. 可调参数

环境变量 (启动桥接前设置, 或在 bat 里 `set`):

| 环境变量 | 默认值 | 说明 |
|----------|--------|------|
| `OPENCODE_MODEL` | `deepseek/deepseek-flash` | 传给 `opencode run --model` 的模型 |
| `OPENCODE_BRIDGE_PORT` | `8765` | 监听端口, 改了以后同步修改脚本里的 `AI_BRIDGE_URL` |
| `OPENCODE_TIMEOUT_SEC` | `180` | 单次 opencode 调用超时秒数 |
| `OPENCODE_CMD` | `PATH` 中的 `opencode` | 指定 opencode 可执行文件路径 |
| `OPENCODE_AGENT` | `exam-answer` | 使用的答题 agent, 设为空字符串则不传 `--agent` |
| `OPENCODE_BATCH_SIZE` | `8` | 批量请求时单次最多合并多少道题 |
| `OPENCODE_MAX_RETRIES` | `1` | 校验失败后定点重问次数 |
| `OPENCODE_EXPLANATION` | `0` | 设为 `1` 时才要求并保存 explanation |
| `OPENCODE_OCR_ENABLED` | `0` | 设为 `1` 时启用本地 OCR 文本替代视觉图片 |
| `OCR_PYTHON` | 自动探测 | 运行 `ocr_worker.py` 且安装了 `rapidocr_onnxruntime` 的 Python |
| `CAMPUS_AGENT_DIR` | `campus` | campus-agent 项目目录, 用于解析各平台登录态和复用网络命令 |

### 与 campus-agent 联动

`campus_agent_bridge.py` 提供只读适配能力:

```powershell
# 查看 campus-agent 目录, 各平台登录态文件, 平台 URL 配置和隧道状态
python campus_agent_bridge.py status

# 输出指定平台登录态文件路径, 例如 zhihuishu / chaoxing / uplus
python campus_agent_bridge.py state zhihuishu

# 读取 campus-agent 配置中的平台 URL
python campus_agent_bridge.py url zhihuishu

# 需要访问 U+ 等内网平台时, 通过 campus-agent 拉起 aTrust 隧道
python campus_agent_bridge.py net-up --timeout 180
```

`zhs_exam_control.py` 已改为通过 `platform_state_path("zhihuishu")` 获取登录态, 不再硬编码 `campus\.auth\zhihuishu\state.json`.

脚本内切换回题库: 把 `getAnswer` 的定义改为 `getAnswerFromTiku` 即可. 若要改 AI 返回值的匹配/提示词, 修改 `opencode_ai_bridge.py` 中的提示词构造与 `answer_validator.py`.

## 4. 桥接服务如何处理题目

- 使用最小答题 agent `exam-answer`, 只保留简短系统提示并禁用工具权限, 避免每次调用加载完整通用 agent 的固定开销.
- 通过 stdin 把紧凑提示词传给 `opencode run --format json --model <MODEL> --agent <AGENT>`, 避免命令行参数转义问题.
- 解析 JSONL 事件流, 拼接 `type == "text"` 文本, 同时从 `step_finish` 事件统计 input/output/reasoning/cache token 和费用.
- 题干和选项中的 `<img src="...">` 会先做 HTML 归一化并替换成 `[图N]`, 图片按 URL 哈希缓存到 `data/cache/images/`, 只把需要视觉理解的图片用 `-f` 附加.
- 默认输出紧凑 JSON, 例如 `{"answers":["B"]}`; 不再要求 `explanation`, 只有 `OPENCODE_EXPLANATION=1` 时开启.
- 答案缓存 key 由归一化题干, 选项, 图片内容哈希, 模型和提示词版本共同决定, 命中缓存时不再调用 opencode.
- 脚本校验答案: 单选题字母越界/多选重复/多空数量不匹配/空答案会被本地修复或触发定点重问; 失败重问只发送失败题目和错误信息.
- 批量接口 `POST /answer/batch` 会把多道缓存未命中的题目合并成一次 opencode 调用, 按 `id` 返回数组结果.
- 选择题会把字母映射回原始选项字符串作为 `values`, 与原脚本 `findMatchedOption` 的匹配逻辑兼容.
- 新增 `GET /stats` 查看 token 汇总, 也可以运行 `python token_usage.py summary`.

## 5. 智慧树批量计划与执行

```powershell
# 1. 从原始题目 JSON 生成统一答案计划, 自动查缓存并批量调用桥接
python zhs_exam_plan.py 智慧树考试_417104654_原始题目.json

# 2. 按统一计划执行: 支持选择题点击和文本题填充, 保存校验, 断点续跑
python zhs_exam_batch.py --answers answer_plan.json

# 3. 查看 token 统计
python token_usage.py summary
```

- 答案计划写入 `answer_plan.json`, 每项包含 `index`, `kind`, `letters`, `values`, `text_values`, `valid`, `cache_hit`.
- 断点文件位于 `data/checkpoints/zhs_exam_<examPaperId>.json`, 已完成题号会跳过; 如已记录提交则直接跳过, 需要强制重跑时加 `--fresh`.
- 保存失败只重试 `saveBatchAnswer`, 切题失败只重试导航, 不会重新调用 AI.
- 旧版仅含 `aiLetters` 的 `智慧树考试_417104654_AI答案.json` 仍然兼容读取.

## 6. 已验证

- 最小答题 agent 单题调用输入约 509 token, 相比默认全局配置中 `input + cache_read` 约 8500 token 的固定开销明显下降.
- 单题接口第二次请求命中内容缓存, AI 调用次数为 0 且返回 0 token.
- 批量接口 3 道不同类型题目一次调用通过, 第二次全部命中缓存.
- 智慧树 417104654 第 1 题 (7 张公式图片) 通过 `zhs_exam_plan.py` 生成计划并回答 A, 第二次生成计划完全命中缓存.
- 原有 JS 两个文件保持 `node --check` 语法检查通过.

## 7. 注意事项

- 图片 OCR 模块已提供但默认关闭: 当前本机通用 RapidOCR 对数学公式会丢失分式结构, 开启 `OPENCODE_OCR_ENABLED=1` 前需要先人工验证识别质量.
- 图片缓存和答案缓存位于 `data/cache/`, 删除对应文件即可强制重新识别或重新调用 AI.
- 桥接服务当前只监听 `127.0.0.1`, 不要改成 `0.0.0.0` 暴露到局域网.
- 修改后的 AI 版脚本会读取 `queryApis` 中的配置但不再使用卡密; 设置面板里原来的题库地址/密钥已无效.
