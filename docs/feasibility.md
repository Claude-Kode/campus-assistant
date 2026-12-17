# Collector 可行性验证

## 目的

在写任何正式采集器之前, 逐个平台确认两件事:

1. **能不能拿到结构化数据** (课表 / 作业 / 考试 / 实验课)
2. **拿到它要付出多大代价** (要不要渲染, 要不要破参数, 会不会被风控)

验证不过的平台不进 P0, 不浪费工期.

---

## 判级标准

| 级别 | 含义 | 后续做法 | 成本 |
|---|---|---|---|
| **A** | 有干净的 XHR JSON 接口, 参数可复现 | httpx 直接复放 | 低 |
| **B** | 数据在 HTML 里, 或关键参数要页面 JS 算 | Playwright 渲染 + DOM 解析, 或 evaluate 取参数 | 中 |
| **C** | 强风控 / 验证码不可绕过 / 拿不到登录态 | 放弃自动采集, 走手动导入 | 高或放弃 |

---

## 统一流程

1. **准备**: 需要 aTrust 的先手动连上.
2. **跑探测**:
   ```powershell
   cd .
   uv run campus probe run <平台key>
   ```
3. **人工浏览**: 登录, 把课表 / 作业 / 考试 / 实验课页面逐个点一遍. 每跳一页自动存 DOM 快照.
4. **结束**: 按 `q` 或关掉浏览器窗口.
5. **判读**:
   ```powershell
   uv run campus probe list <平台key> --only-json
   uv run campus probe show <平台key> <seq>
   ```

> 登录态存在 `.auth/<平台key>/`, 下次同平台不用重登. 录制在 `data/raw/<平台key>/<时间戳>/`.

---

## 验证记录

### 1. 实践教学综合管理系统 (`swust-sjjx`) - **已验证 A/B**

西南科技大学, 厂商 中新天达 (`zxtdsjjx.cn`), JBoss + Struts2 + JSP.

| 项 | 结果 | 证据 |
|---|---|---|
| 状态 | **已打通, 可采集** | 抓到 53 个实验项目 |
| 入口 | `https://sjjx.dean.swust.edu.cn/swust/` | aTrust 应用列表 |
| **学生真实登录方式** | **CAS 换票, 没有密码** | - |
| 本地 login.jsp | 存在但不是主路径 (md5 + 4 位验证码), 学生不走这里 | 实测账号被拒 |
| CAS ticket 校验端点 | `https://sjjx.dean.swust.edu.cn/swust/` **必须带结尾斜杠** | 少了斜杠返回 JBossWeb 500 |
| 换票链路 | CAS `?service=<app>` -> 302 `?ticket=ST-...` -> 302 `/aexp/stuIndex.jsp` | 实测成功 |
| 页面架构 | frameset: `stuTop.jsp` / `stuLeft.jsp` / `stuNotice.jsp` | 首页 HTML |
| 隔离方式 | L3VPN (aTrust 隧道), 只对校内源 IP 放行 | 隧道断开时 RST |
| 级别 | **B** (服务端渲染 HTML 表格) | - |

已实现: `campus/collectors/swust_sjjx/cas.py` (通用 CAS 换票).

可采集的数据:

| 页面 | URL | 内容 |
|---|---|---|
| 实验课表 | `/teachn/teachnAction/index.action` | 14 条/页, 共 53 个实验项目 |
| 调停课通知 | 同上, 表 0 | 7 条调课记录 |
| 成绩查询 | `/teachn/teachnAction/bookScore.action` | 带学期/课程筛选 |
| 通知公告 | `/aexp/stuNotice.jsp` | 25 条 |

**没有实验报告提交功能** - 系统里搜不到"报告"字样, 与"报告在 QQ/钉钉群通知"一致.

分页坑: `pageNum=1` 和 `0` 返回同一页, 真正的第 2 页在 `pageNum=2`.

---

### 2. 西南科技大学教务系统 (`swust-jwxt`) - **已验证 A**

**正方** 新版, `https://jwxt.swust.edu.cn`.

| 项 | 结果 | 证据 |
|---|---|---|
| 状态 | **已打通, 可采集** | 课表 19 条 / 考试 5 条 |
| 登录入口 | `https://jwxt.swust.edu.cn/sso/zfiotlogin` | aTrust 应用列表 |
| 换票链路 | CAS -> 302 `/sso/zfiotlogin` -> 302 `/ticketlogin?uid=...&verify=...` -> `/xtgl/index_initMenu.html` | 实测成功 |
| 前端形态 | `/jw-base/#/jw/homepage` 的 SPA | 首页 JS 跳转 |
| **经典 `/jwglxt/` 前缀不存在** | 直接根路径 `/kwgl/...`, `/kbcx/...` | 404 对比 |
| 级别 | **A** (纯 JSON 接口) | - |

核心接口:

| 功能 | 方法和路径 | 参数 |
|---|---|---|
| 课表(整学期) | `POST /jw/controller/common/sykbsj/getXskbByParam` | `{"jsdm":"xs","xnm":"2026","xqm":"3","kbzl":"xq"}` |
| 课表(按周) | 同上 | `{"xnm":"2026","xqm":"3","kbzl":"zc","zs":"14"}` |
| 当前周次 | `GET /jw/controller/common/sykbsj/getDqzc` | - |
| 考试 | `POST /kwgl/kscx_cxXsksxxIndex.html?doType=query&gnmkdm=N358105` | `xnm` / `xqm` / `queryModel.*` |
| 成绩 | `/cjcx/cjcx_cxDgXscj.html` | 同上 |
| 菜单树 | `GET /xbsy/xbsy_cxJsxsMenuList.html` | - |

课表字段: `kcmc`(课程) `xqjmc`(星期) `jcs`(节次) `cdmc`(地点) `xm`(教师) `zcd`(周次) `xf`(学分) `kch`(课程号).

注意: 响应里每个对象带几百个无关字段, 必须挑字段取, 不能整条存.

---

### 3. 学习通 (`chaoxing`)

| 项 | 结果 |
|---|---|
| 状态 | 未开始 |
| 入口 | `https://www.chaoxing.com/` |
| 级别 | |

笔记: 接口域名通常在 `mooc1.chaoxing.com`, 部分参数 (`enc` 等) 由页面 JS 生成.

---

### 4. 智慧树 / 知到 (`zhihuishu`)

| 项 | 结果 |
|---|---|
| 状态 | 未开始 |
| 入口 | `https://www.zhihuishu.com/` |
| 级别 | |

笔记: 知到 App 与智慧树共用账号, 先确认网页端能否覆盖 App 端内容.

---

### 5. 学堂在线 (`xuetangx`)

| 项 | 结果 |
|---|---|
| 状态 | 已跑通抓包, 未登录 |
| 入口 | `https://www.xuetangx.com/` |
| 接口特征 | `https://www.xuetangx.com/api/v1/lms/...`, 纯 JSON, 无需登录即可访问公开部分 |
| 预测级别 | **A** (登录后大概率仍是同一套 REST 接口) |

---

### 6. 对分易 (`duifenyi`)

| 项 | 结果 |
|---|---|
| 状态 | 未开始 |
| 入口 | 待确认 (`www.duifenyi.cn` / `.com` 从本机连不上) |
| 级别 | |

---

### 7. U+ (`uplus`)

| 项 | 结果 |
|---|---|
| 状态 | 未开始 |
| 入口 | 待确认 (优学院? U校园? 学校自建?) |
| 级别 | |

---

## 汇总

| # | 平台 | 级别 | 采集范围 | 结论 |
|---|---|---|---|---|
| 1 | 实践教学 | **B 已验证** | 实验项目 53 条 / 调停课 / 成绩 | 可采集 |
| 2 | 教务系统 | **A 已验证** | 课表 19 条 / 考试 5 条 / 成绩 | 可采集, 主数据源 |
| 3 | 学习通 | ? | 作业 / 考试 | 未开始 |
| 4 | 智慧树 | ? | 网课进度 | 未开始 |
| 5 | 学堂在线 | A (预测) | 网课进度 | 抓包已验证 |
| 6 | 对分易 | ? | 作业 | 等入口 URL |
| 7 | U+ | ? | ? | 等确认是什么 |

## 登录方式总览

一次 CAS 扫码 (钉钉/微信), 换来对全部子系统的访问权:

```
aTrust 门户扫码
   -> CAS TGC (cas.swust.edu.cn, 持久化)
      -> ticket -> jwxt.swust.edu.cn      正方教务 (A)
      -> ticket -> sjjx.dean.swust.edu.cn 实践教学 (B)
      -> ticket -> sysgl / yzs / lib / npm ... 其它 57 个系统
```

TGC 存在 `.auth/swust-atrust/state.json`, 过期才需要重新扫码.
aTrust 隧道必须连着 (L3VPN 来源校验), 但那是客户端的事, 与身份无关.

## 可复用的脚本

| 脚本 | 用途 |
|---|---|
| `scripts/cas_login.py <service> --key <名>` | 通用 CAS 换票并保存会话 |
| `scripts/list_atrust_apps.py` | 列出全部 57 个校园系统及地址 |
| `scripts/parse_kb.py` | 教务课表 -> 干净表格 |
| `scripts/jwxt_exam.py` | 教务考试安排 |
| `scripts/sjjx_map.py` / `sjjx_teachn.py` | 实践教学页面结构 |
| `scripts/export_snapshot.py` | **三个数据源合成一份 JSON 快照** |


排期原则: **先做级别 A 且信息量最大的平台**, 一个平台跑通端到端 (采集 → 解析 → 结构化 JSON), 再复制到下一个.
