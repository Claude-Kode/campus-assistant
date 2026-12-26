"""命令行入口.

所有命令都在这里注册, 业务逻辑放在各层模块:
    access/      隧道, 登录态, 登录策略, 抓包探测
    adapters/    各平台采集器 (jwxt, sjjx, uplus, zhihuishu, chaoxing, duifene, xuetangx)
    data/        日程/学期等本地事实数据
    processing/  同步与跨平台汇总
    output/      渲染导出与邮件
"""

from __future__ import annotations

import sys


def _force_utf8_console() -> None:
    """只在输出被重定向时强制 UTF-8.

    真正的 Windows 控制台由 Python 原生走 WriteConsoleW, 编码本来就正确;
    去改 SetConsoleOutputCP 会污染父进程 shell 的代码页, 反而制造问题.
    """
    if sys.platform != "win32":
        return
    if sys.stdout.isatty():
        return
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass


_force_utf8_console()

import json  # noqa: E402
from pathlib import Path  # noqa: E402
from typing import Any  # noqa: E402

import typer  # noqa: E402
from rich.console import Console
from rich.table import Table
from rich.text import Text

from camp.access import net
from camp.adapters.jwxt import exams as jwxt_exams
from camp.config import DATA_DIR, RAW_DIR, ensure_dirs
from camp.devtools.probe.presets import PRESETS
from camp.devtools.probe.runner import run_probe

app = typer.Typer(no_args_is_help=True, add_completion=False)
probe_app = typer.Typer(no_args_is_help=True, help="可行性验证: 抓包探测")
net_app = typer.Typer(no_args_is_help=True, help="aTrust 隧道检查")
login_app = typer.Typer(no_args_is_help=True, help="登录态维护")
zhs_app = typer.Typer(no_args_is_help=True, help="智慧树作业")
cal_app = typer.Typer(no_args_is_help=True, help="日程表")
hw_app = typer.Typer(no_args_is_help=True, help="作业清单与提交")
uplus_app = typer.Typer(no_args_is_help=True, help="U+ 平台")
cx_app = typer.Typer(no_args_is_help=True, help="学习通")
dfn_app = typer.Typer(no_args_is_help=True, help="对分易")
xtx_app = typer.Typer(no_args_is_help=True, help="学堂在线")
sjjx_app = typer.Typer(no_args_is_help=True, help="实践教学")
app.add_typer(probe_app, name="probe")
app.add_typer(net_app, name="net")
app.add_typer(login_app, name="login")
app.add_typer(zhs_app, name="zhs")
app.add_typer(cal_app, name="cal")
app.add_typer(hw_app, name="hw")
app.add_typer(uplus_app, name="uplus")
app.add_typer(cx_app, name="cx")
app.add_typer(dfn_app, name="dfn")
app.add_typer(xtx_app, name="xtx")
app.add_typer(sjjx_app, name="sjjx")

console = Console()


# ---------------------------------------------------------------- 工具


def _latest_dir(platform: str) -> Path:
    base = RAW_DIR / platform
    if not base.is_dir():
        raise SystemExit(f"还没有 {platform} 的录制记录: {base}")
    dirs = sorted(p for p in base.iterdir() if p.is_dir())
    if not dirs:
        raise SystemExit(f"{base} 下没有录制目录")
    return dirs[-1]


def _load_index(directory: Path) -> list[dict[str, Any]]:
    index = directory / "index.json"
    if not index.exists():
        raise SystemExit(f"缺少 index.json: {directory}")
    return json.loads(index.read_text(encoding="utf-8"))


def _short(url: str, width: int = 90) -> str:
    return url if len(url) <= width else url[: width - 3] + "..."


# ---------------------------------------------------------------- 顶层


@app.command("init")
def init_cmd(
    force: bool = typer.Option(False, "--force", help="覆盖已有的配置文件"),
) -> None:
    """首次使用: 从 examples/ 生成 config/app.json, config/semester.json, vault/credentials.json."""
    import shutil

    from camp.config import CONFIG_DIR, EXAMPLES_DIR, VAULT_DIR

    ensure_dirs()
    pairs = [
        (EXAMPLES_DIR / "app.json", CONFIG_DIR / "app.json"),
        (EXAMPLES_DIR / "semester.json", CONFIG_DIR / "semester.json"),
        (EXAMPLES_DIR / "credentials.json", VAULT_DIR / "credentials.json"),
    ]
    for src, dst in pairs:
        if not src.exists():
            console.print(f"[yellow]缺少模板: {src}[/]")
            continue
        if dst.exists() and not force:
            console.print(f"已存在, 跳过: {dst}")
            continue
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        console.print(f"已生成: {dst}")
    console.print("请按需修改 config/app.json 和 vault/credentials.json, 也可用环境变量覆盖凭据.")


@app.command("bridge")
def bridge_cmd() -> None:
    """启动本地 AI 答题桥接服务 (默认 127.0.0.1:8765, 调 opencode run)."""
    from camp.solve import bridge

    bridge.main()


@app.command("hotspot")
def hotspot_cmd(
    port: int = typer.Option(8766, "--port", "-p", help="监听端口"),
    host: str = typer.Option("0.0.0.0", "--host", help="监听地址"),
    mdns: bool = typer.Option(True, "--mdns/--no-mdns", help="广播 camp.local 方便手机访问"),
) -> None:
    """启动热点日程服务: 手机浏览器打开后日程变更自动实时出现."""
    from camp.hotspot import server

    ip = server.primary_ip()
    console.print("[bold]热点日程服务[/]")
    if mdns:
        console.print(f"  手机访问: [cyan]http://{server.DEFAULT_HOSTNAME}:{port}/[/]  (如浏览器不支持 .local 改用直连地址)")
    console.print(f"  直连地址: [cyan]http://{ip}:{port}/[/]")
    console.print(f"  CalDAV  : http://{ip}:5232/camp/camp-calendar/")
    console.print("[dim]电脑更新日程后手机会自动刷新; 按 Ctrl+C 停止[/]")
    try:
        server.serve(host=host, port=port, enable_mdns=mdns)
    except OSError as exc:
        console.print(f"[red]启动失败: {exc}[/]")
        raise SystemExit(1)


@app.command("zhs-auto", context_settings={"allow_extra_args": True, "ignore_unknown_options": True})
def zhs_auto_cmd(ctx: typer.Context) -> None:
    """智慧树任务入口: 透传参数给 camp.execute.zhihuishu.runner.

    例: camp zhs-auto courses / tasks --course 1 / run --course 1 --dry-run
    """
    from camp.execute.zhihuishu import runner

    argv = list(ctx.args)
    sys.argv = ["camp zhs-auto", *argv]
    raise SystemExit(runner.main())


@app.command("task", context_settings={"allow_extra_args": True, "ignore_unknown_options": True})
def task_cmd(ctx: typer.Context) -> None:
    """多平台任务入口: courses / tasks / status / run / verify.

    例: camp task --platform duifene courses
        camp task --platform zhihuishu run --course 1 --dry-run
        camp task verify --all
    """
    from camp.task import runner as task_runner

    argv = list(ctx.args)
    sys.argv = ["camp task", *argv]
    raise SystemExit(task_runner.main(include_platform=True))


@app.command("token-stats")
def token_stats_cmd(
    date: str = typer.Option("", "--date", help="只统计指定日期 YYYY-MM-DD"),
) -> None:
    """查看 AI 解题 token 用量汇总."""
    from camp.solve.usage import summarize_usage

    console.print_json(json.dumps(summarize_usage(date=date or None), ensure_ascii=False))


@app.command("platforms")
def platforms_cmd() -> None:
    """列出登记过的目标平台."""
    table = Table(show_header=True, header_style="bold", box=None)
    table.add_column("key", style="cyan", no_wrap=True)
    table.add_column("名称")
    table.add_column("默认入口", overflow="fold")
    table.add_column("备注", overflow="fold")

    for preset in PRESETS.values():
        table.add_row(
            preset.key,
            preset.name,
            Text(preset.start_url or "-", style="dim"),
            Text(preset.hint or "-", style="dim"),
        )
    console.print(table)


# ---------------------------------------------------------------- net

@net_app.command("status")
def net_status_cmd() -> None:
    """检查 aTrust 隧道 / jwxt 会话, 一行输出."""
    console.print(net.status_line())


@net_app.command("up")
def net_up_cmd(
    timeout: int = typer.Option(180, "--timeout", "-t", help="等待扫码的秒数"),
) -> None:
    """隧道断开时拉起 aTrust 客户端, 等它连上."""
    if net.tunnel_up() and net.jwxt_reachable():
        console.print("tunnel=up jwxt=yes")
        return
    console.print("隧道未通, 正在拉起 aTrust 客户端...")
    ok = net.ensure_tunnel(timeout)
    console.print(
        f"tunnel={'up' if ok else 'down'} "
        f"jwxt={'yes' if net.jwxt_reachable() else 'no'}"
    )


# ---------------------------------------------------------------- login

@login_app.command("cas")
def login_cas_cmd(
    timeout: int = typer.Option(900, "--timeout", "-t", help="等待扫码的秒数"),
) -> None:
    """CAS 钉钉扫码登录 (账号密码和短信入口已被学校注释掉)."""
    from camp.access.login.cas_qr import login_via_qr

    ok = login_via_qr(timeout=timeout)
    console.print("登录成功" if ok else "登录未完成")


@net_app.command("ensure")
def net_ensure_cmd(
    timeout: int = typer.Option(180, "--timeout", "-t", help="等待扫码的秒数"),
) -> None:
    """一条命令确保隧道和 jwxt 会话可用: 断了就弹 aTrust."""
    _ensure_jwxt(timeout)
    console.print("OK tunnel=up jwxt=ready")


# ---------------------------------------------------------------- 业务


def _ensure_jwxt(timeout: int = 180) -> None:
    """隧道没通 -> 拉起 aTrust 等扫码; 会话过期 -> TGC 换票, 不行提示扫码."""
    if not net.tunnel_up() or not net.jwxt_reachable():
        console.print("aTrust 未连接, 正在拉起客户端...")
        if not net.ensure_tunnel(timeout=timeout):
            raise SystemExit("aTrust 未连上, 扫码后重试")

    if net.jwxt_session_ok():
        return

    from camp.access.login.jwxt_tgc import login_with_tgc

    console.print("jwxt 会话失效, 尝试用 CAS TGC 续期...")
    if not login_with_tgc():
        raise SystemExit("TGC 已过期, 先跑 uv run camp login cas 扫码")


@app.command("exams")
def exams_cmd(
    show_past: bool = typer.Option(False, "--all", help="同时列出已结束的考试"),
) -> None:
    """实时查询教务系统考试安排, 紧凑输出."""
    _ensure_jwxt()
    week, data = jwxt_exams.fetch_exams()
    path = jwxt_exams.write(week, data)
    console.print(jwxt_exams.format_compact(week, data, show_past=show_past))
    console.print(f"[dim]{path}[/]")


@app.command("refresh")
def refresh_cmd(
    timeout: int = typer.Option(900, "--timeout", "-t", help="等待扫码的秒数"),
) -> None:
    """一条命令: 检查/拉起 aTrust -> TGC 静默续期 -> 必要时扫码登录 -> 查询考试."""
    from camp.access.login.cas_qr import login_via_qr
    from camp.access.login.jwxt_tgc import login_with_tgc

    if not net.tunnel_up() or not net.jwxt_reachable():
        console.print("aTrust 未连接, 正在拉起客户端...")
        if not net.ensure_tunnel(timeout=180):
            raise SystemExit("aTrust 未连上, 扫码后重试")

    if not net.jwxt_session_ok():
        console.print("jwxt 会话过期, 尝试用 CAS TGC 静默续期...")
        if not login_with_tgc():
            console.print("TGC 也过期, 打开钉钉扫码登录...")
            if not login_via_qr(timeout=timeout):
                raise SystemExit("CAS 登录未完成")

    week, data = jwxt_exams.fetch_exams()
    path = jwxt_exams.write(week, data)
    console.print(jwxt_exams.format_compact(week, data))
    console.print(f"[dim]{path}[/]")


@app.command("scores")
def scores_cmd(
    all_terms: bool = typer.Option(False, "--all", help="遍历多个学年, 导出全部成绩"),
    xnm: str = typer.Option(None, "--xnm", help="学年, 如 2026, 默认取配置 jwxt.xnm"),
    xqm: str = typer.Option(None, "--xqm", help="学期: 3 秋 / 12 春, 默认取配置 jwxt.xqm"),
    out: str = typer.Option(None, "--out", help="导出目录, 默认桌面"),
    export: bool = typer.Option(True, "--export/--no-export", help="是否导出到桌面"),
) -> None:
    """教务成绩查询: 课程 / 学分 / 成绩 / 绩点."""
    from datetime import datetime

    from camp import settings
    from camp.adapters.jwxt import scores
    from camp.output import exporter

    _ensure_jwxt()
    if all_terms:
        rows = scores.fetch_history()
    else:
        params = settings.jwxt_params()
        rows = scores.fetch_scores(
            xnm or str(params.get("xnm") or ""),
            xqm or str(params.get("xqm") or ""),
        )
    if not rows:
        raise SystemExit("没有查到成绩 (可能该学期还没出分, 试试 --all)")
    fetched_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    console.print(scores.format_compact(rows))
    if export:
        md_path = exporter.export_scores(rows, fetched_at, out)
        console.print(f"md : {md_path}")


@app.command("courses")
def courses_cmd(
    snapshot: bool = typer.Option(False, "--snapshot", help="只用本地课表快照, 不走网络"),
    out: str = typer.Option(None, "--out", help="导出目录, 默认桌面"),
    export: bool = typer.Option(True, "--export/--no-export", help="是否导出到桌面"),
) -> None:
    """本学期课程总表: 课程号 / 学分 / 教师 / 周次 / 上课时间."""
    from camp.output import exporter
    from camp.adapters.jwxt import courses

    use_live = not snapshot and net.tunnel_up() and net.jwxt_reachable() and net.jwxt_session_ok()
    data = courses.fetch(use_live=use_live)
    path = courses.write(data)
    console.print(courses.format_compact(data))
    console.print(f"[dim]{path}[/]")
    if export:
        md_path = exporter.export_courses(data, out)
        console.print(f"md : {md_path}")


@app.command("exam-export")
def exam_export_cmd(
    live: bool = typer.Option(False, "--live", help="先实时查一次教务 (需要隧道), 默认用缓存"),
    out: str = typer.Option(None, "--out", help="输出目录, 默认桌面"),
) -> None:
    """把考试安排导出成 Markdown 到桌面."""
    from datetime import datetime

    from camp.output import exporter

    if live:
        _ensure_jwxt()
        week, items = jwxt_exams.fetch_exams()
        fetched_at = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        jwxt_exams.write(week, items)
    else:
        path = DATA_DIR / "out" / "exams-latest.json"
        if not path.exists():
            raise SystemExit("还没有考试缓存, 先跑 camp exams")
        data = json.loads(path.read_text(encoding="utf-8"))
        week = data.get("current_week") or "?"
        items = data.get("exams") or []
        fetched_at = data.get("fetched_at") or "?"

    md_path = exporter.export_exams(week, items, fetched_at, out)
    console.print(f"md : {md_path}")


@app.command("report")
def report_cmd(
    days: int = typer.Option(7, "--days", "-d", help="只看未来 N 天"),
) -> None:
    """读缓存, 输出未来 N 天的考试, 不发网络请求."""
    from datetime import date, datetime, timedelta

    path = DATA_DIR / "out" / "exams-latest.json"
    if not path.exists():
        raise SystemExit("还没有考试缓存, 先跑 camp exams")

    data = json.loads(path.read_text(encoding="utf-8"))
    today = date.today()
    limit = today + timedelta(days=days)

    rows = [f"考试缓存 {data.get('fetched_at')} | 第 {data.get('current_week')} 周"]
    for exam in data.get("exams") or []:
        if not exam.get("date"):
            rows.append(f"待定          {exam['course']}")
            continue
        day = datetime.strptime(exam["date"], "%Y-%m-%d").date()
        if not (today <= day <= limit):
            continue
        rows.append(
            f"{exam['date'][5:]} {exam['start']}  {exam['course']}  "
            f"{exam['location']}  座位{exam['seat']}"
        )
    console.print("\n".join(rows))


# ---------------------------------------------------------------- 智慧树


@zhs_app.command("login")
def zhs_login_cmd(
    timeout: int = typer.Option(900, "--timeout", "-t", help="等待登录完成的秒数"),
) -> None:
    """打开窗口登录智慧树, 表单自动填, 滑块由你拖."""
    from camp.access.login.zhs import ensure_login

    ok = ensure_login(timeout=timeout)
    raise SystemExit(0 if ok else 1)


@zhs_app.command("list")
def zhs_list_cmd(
    timeout: int = typer.Option(45, "--timeout", "-t", help="等待接口返回的秒数"),
) -> None:
    """抓作业清单并写缓存."""
    from camp.adapters.zhihuishu import tasks

    try:
        data = tasks.fetch(timeout=timeout)
    except tasks.NeedsLogin as exc:
        raise SystemExit(f"登录态失效: {exc}\n先跑 uv run camp zhs login")
    path = tasks.write(data)
    console.print(tasks.format_compact(data))
    console.print(f"[dim]{path}[/]")


@zhs_app.command("report")
def zhs_report_cmd(
    days: int = typer.Option(30, "--days", "-d", help="只看未来 N 天"),
    all_: bool = typer.Option(False, "--all", help="列出全部可提交作业 (未结束或可补交)"),
) -> None:
    """读缓存, 不发网络请求. 只统计可提交作业."""
    from datetime import datetime, timedelta

    from camp.adapters.zhihuishu import tasks as zhs_tasks
    from camp.processing.homework import is_submittable

    path = zhs_tasks.OUT / "tasks.json"
    if not path.exists():
        raise SystemExit("还没有作业缓存, 先跑 camp zhs list")

    data = json.loads(path.read_text(encoding="utf-8"))
    now = datetime.now()
    limit = now + timedelta(days=days)
    rows = [f"作业缓存 {data.get('fetched_at')}"]
    pending = [
        t for t in (data.get("tasks") or [])
        if is_submittable(
            {
                "due": (t.get("end") or "")[:16] or None,
                "status": t.get("status") or "",
                "done": t.get("done"),
            },
            now,
        )
    ]
    pending.sort(key=lambda t: t.get("end") or "9999")
    for task in pending:
        end_text = task.get("end")
        if end_text:
            end = datetime.strptime(end_text, "%Y-%m-%d %H:%M:%S")
            if not all_ and end > limit:
                continue
            rows.append(f"{end_text[5:16]}  {task['name']}  ({task['status']})")
        else:
            rows.append(f"截止时间未知  {task['name']}  ({task['status']})")
    if len(rows) == 1:
        rows.append("没有可提交的作业")
    console.print("\n".join(rows))


# ---------------------------------------------------------------- 日程表


@app.command("sync")
def sync_cmd(
    force: bool = typer.Option(False, "--force", help="忽略 24 小时阈值, 全部刷新"),
    hours: int = typer.Option(24, "--hours", help="超过多少小时未刷新就同步"),
    only: str = typer.Option("", "--only", help="只刷指定平台, 逗号分隔"),
) -> None:
    """全平台异步同步: 超过 N 小时才刷新, 需要人工的窗口并行弹出."""
    from camp.processing import sync

    only_list = [x.strip() for x in only.split(",") if x.strip()] if only else None
    results = sync.run(force=force, hours=hours, only=only_list)

    if "_skipped" in results:
        skipped = results["_skipped"]
        todo = results["_todo"]
        if not todo:
            console.print(f"全部平台在 {hours} 小时内已刷新, 无需同步: {', '.join(skipped)}")
            return
        console.print(f"待刷新: {', '.join(todo)}  (跳过: {', '.join(skipped)})")

    for platform, status in results.items():
        if platform.startswith("_"):
            continue
        console.print(f"{platform:<12} {status}")
    needs = [p for p, s in results.items() if isinstance(s, str) and s.startswith("needs_")]
    if needs:
        console.print(f"[yellow]需要人工: {', '.join(needs)}[/]")
    _auto_sync_calendar()


@app.command("sync-status")
def sync_status_cmd() -> None:
    """查看各平台上次刷新时间."""
    from datetime import datetime

    from camp.processing import sync as sync_mod

    state = sync_mod.load_state()
    now = datetime.now()
    for p in sync_mod.PLATFORMS:
        raw = state.get(p)
        if raw:
            last = datetime.strptime(raw, "%Y-%m-%d %H:%M:%S")
            age = (now - last).total_seconds() / 3600
            flag = "过期" if age >= 24 else "新鲜"
            console.print(f"{p:<12} {raw}  {age:.1f}h  {flag}")
        else:
            console.print(f"{p:<12} 从未刷新")
    if sync_mod.STATE.exists():
        console.print(f"[dim]{sync_mod.STATE}[/]")


@app.command("send")
def send_cmd(
    files: list[str] = typer.Argument(..., help="要发送的文件"),
    subject: str = typer.Option("", "--subject", "-s", help="邮件主题"),
) -> None:
    """通过配置好的 SMTP 邮箱把文件发给自己 or 指定收件人."""
    from camp.output import mail

    try:
        to = mail.send(files, subject=subject)
    except Exception as exc:
        raise SystemExit(f"发送失败: {exc}")
    console.print(f"已发送 -> {to}")


@app.command("profile")
def profile_cmd() -> None:
    """显示当前个人信息 (密码脱敏), 数据来自 vault/credentials.json."""
    from camp import credentials

    data = credentials.load()
    sid = str(data.get("student_id") or "")
    phone = str(data.get("phone") or "")
    pwd = str(data.get("password") or "")
    masked_phone = (phone[:3] + "****" + phone[-4:]) if len(phone) >= 8 else phone
    console.print(f"学号  {sid}")
    console.print(f"手机  {masked_phone}")
    console.print(f"密码  {'*' * len(pwd)}  ({len(pwd)} 位)")
    platforms = data.get("platforms") or {}
    if platforms:
        console.print(f"平台覆盖  {', '.join(platforms)}")
    console.print(f"[dim]{credentials.PATH}[/]")


@app.command("semester")
def semester_cmd(
    all_: bool = typer.Option(False, "--all", help="列出所有学期"),
) -> None:
    """学期与校历: 起始日 / 当前周次 / 节假日."""
    from camp.data import semester

    data = semester.load()
    if all_:
        for item in data.get("semesters") or []:
            console.print(
                f"{item.get('id')}  {item.get('name')}  "
                f"{item.get('start')} ~ {item.get('end')}  共 {item.get('weeks')} 周"
            )
        return
    console.print(semester.summary(data))


def _sync_calendar(start=None, days: int = 14) -> tuple[dict, object]:
    """把日程写入 Radicale 和静态 feed, 并在后台启动发布后置脚本."""
    import os
    import subprocess
    from datetime import date

    from camp import settings
    from camp.data import agenda
    from camp.output import exporter

    if start is None:
        start = date.today()
    data = agenda.load()
    result = exporter.export_radicale_calendar(data, start, days)
    feed_path = exporter.export_feed_ics(data, start, days)
    hook = settings.sync_hook()
    if hook and hook.exists():
        env = dict(os.environ)
        env["CAMP_FEED_FILE"] = str(feed_path)
        try:
            kwargs: dict = {
                "env": env,
                "stdin": subprocess.DEVNULL,
                "stdout": subprocess.DEVNULL,
                "stderr": subprocess.DEVNULL,
                "close_fds": True,
            }
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            # 后台执行可选的同步后置脚本, 不阻塞当前命令.
            subprocess.Popen(
                ["powershell.exe", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(hook)],
                **kwargs,
            )
        except Exception as exc:
            console.print(f"[yellow]同步后置脚本失败: {exc}[/]")
    return result, feed_path


def _auto_sync_calendar(target_day: str | None = None) -> None:
    """手动改动日程后立即同步到 Radicale 和本地 feed.ics."""
    from datetime import date

    days = 60
    if target_day:
        try:
            delta = (date.fromisoformat(target_day) - date.today()).days + 1
            days = max(days, delta)
        except ValueError:
            pass
    try:
        result, _ = _sync_calendar(days=days)
        console.print(f"已同步手机日程 ({result['events']} 个事件)")
    except Exception as exc:
        console.print(f"[yellow]手机同步失败: {exc}[/]")


@cal_app.command("add")
def cal_add(
    title: str = typer.Argument(..., help="事项名称"),
    day: str = typer.Option(None, "--date", "-d", help="一次性事项的日期 YYYY-MM-DD"),
    weekday: str = typer.Option(None, "--weekday", "-w", help="每周重复: 1-7 或 周一"),
    weeks: str = typer.Option(None, "--weeks", help="每周重复的周次, 如 1-16 / 1-8,10-16"),
    time_text: str = typer.Option(None, "--time", "-t", help="时间 08:00 或 08:00-09:40"),
    place: str = typer.Option("", "--place", "-p", help="地点"),
    note: str = typer.Option("", "--note", "-n", help="备注"),
    kind: str = typer.Option("event", "--kind", "-k", help="event / class / task"),
) -> None:
    """添加日程. 一次性用 --date, 每周重复用 --weekday + --weeks."""
    from datetime import datetime

    from camp.data import agenda

    data = agenda.load()
    start, end = agenda.parse_time(time_text) if time_text else (None, None)

    if day:
        try:
            datetime.strptime(day, "%Y-%m-%d")
        except ValueError:
            raise SystemExit("日期格式应为 YYYY-MM-DD")
        event = agenda.add_event(
            data, title=title, kind=kind, date=day, start=start, end=end,
            place=place, note=note, source="manual",
        )
    elif weekday:
        wd = agenda.parse_weekday(weekday)
        if not wd:
            raise SystemExit("weekday 只支持 1-7 或 周一..周日")
        if not weeks:
            raise SystemExit("每周重复需要 --weeks")
        week_list = agenda.parse_weeks(weeks)
        if not week_list:
            raise SystemExit("周次解析失败")
        event = agenda.add_event(
            data, title=title, kind=kind, weekday=wd, weeks=week_list,
            start=start, end=end, place=place, note=note, source="manual",
        )
    else:
        raise SystemExit("要么给 --date, 要么给 --weekday + --weeks")

    agenda.save(data)
    console.print(f"已添加 #{event['id']}  {title}")
    _auto_sync_calendar(day or (event.get("date") if not weekday else None))


@cal_app.command("week")
def cal_week(
    offset: int = typer.Option(0, "--offset", "-o", help="0 本周, -1 上周, 1 下周"),
) -> None:
    """输出当前周次的日程表."""
    from datetime import date, timedelta

    from camp.data import agenda

    anchor = date.today() + timedelta(days=offset * 7)
    console.print(agenda.render_week(agenda.load(), anchor))


@cal_app.command("day")
def cal_day(
    day: str = typer.Option(None, "--date", "-d", help="默认今天"),
) -> None:
    """输出某一天的日程."""
    from datetime import date, datetime

    from camp.data import agenda

    target = datetime.strptime(day, "%Y-%m-%d").date() if day else date.today()
    console.print(agenda.render_day(agenda.load(), target))


@cal_app.command("ls")
def cal_ls(
    days: int = typer.Option(14, "--days", "-n", help="往后看几天"),
) -> None:
    """列出未来 N 天里有安排的日子."""
    from datetime import date, timedelta

    from camp.data import agenda

    today = date.today()
    console.print(agenda.render_range(agenda.load(), today, today + timedelta(days=days)))


@cal_app.command("rm")
def cal_rm(event_id: int = typer.Argument(..., help="事件 id")) -> None:
    """删除一条日程."""
    from camp.data import agenda

    data = agenda.load()
    event = agenda.remove_event(data, event_id)
    if not event:
        raise SystemExit(f"没有 id={event_id} 的日程")
    agenda.save(data)
    console.print(f"已删除 #{event_id}  {event.get('title')}")
    _auto_sync_calendar(event.get("date"))


@cal_app.command("edit")
def cal_edit(
    event_id: int = typer.Argument(..., help="事件 id"),
    title: str = typer.Option(None, "--title", help="改名称"),
    time_text: str = typer.Option(None, "--time", "-t", help="改时间 08:00 或 08:00-09:40"),
    place: str = typer.Option(None, "--place", "-p", help="改地点"),
    teacher: str = typer.Option(None, "--teacher", help="改教师"),
    note: str = typer.Option(None, "--note", "-n", help="改备注"),
    weeks: str = typer.Option(None, "--weeks", help="改周次 1-16 / 1-8,10-16"),
    day: str = typer.Option(None, "--date", "-d", help="改一次性日期 YYYY-MM-DD"),
) -> None:
    """修改一条日程的字段 (只改传入的)."""
    from datetime import datetime

    from camp.data import agenda

    data = agenda.load()
    event = agenda.find_event(data, event_id)
    if not event:
        raise SystemExit(f"没有 id={event_id} 的日程")
    changed = []
    if title is not None:
        event["title"] = title
        changed.append("title")
    if time_text is not None:
        start, end = agenda.parse_time(time_text)
        event["start"] = start
        event["end"] = end
        changed.append("time")
    if place is not None:
        event["place"] = place
        changed.append("place")
    if teacher is not None:
        event["teacher"] = teacher
        changed.append("teacher")
    if note is not None:
        event["note"] = note
        changed.append("note")
    if weeks is not None:
        week_list = agenda.parse_weeks(weeks)
        if not week_list:
            raise SystemExit("周次解析失败")
        event["weeks"] = week_list
        changed.append("weeks")
    if day is not None:
        try:
            datetime.strptime(day, "%Y-%m-%d")
        except ValueError:
            raise SystemExit("日期格式应为 YYYY-MM-DD")
        event["date"] = day
        changed.append("date")
    if not changed:
        console.print("没有要改的字段")
        return
    agenda.save(data)
    console.print(f"已修改 #{event_id}: {', '.join(changed)}  ->  {event.get('title')}")
    _auto_sync_calendar(day or event.get("date"))


@cal_app.command("skip")
def cal_skip(
    event_id: int = typer.Argument(..., help="事件 id"),
    week: str = typer.Option(None, "--week", "-w", help="跳过的周次, 如 16 或 16,17"),
    day: str = typer.Option(None, "--date", "-d", help="跳过的日期, 逗号分隔"),
    pause: bool = typer.Option(False, "--pause", help="整门暂停"),
    resume: bool = typer.Option(False, "--resume", help="恢复暂停"),
    undo: bool = typer.Option(False, "--undo", help="清除所有跳过标记"),
) -> None:
    """某次课不上 / 课程暂停. 例: cal skip 13 --week 16; cal skip 13 --date 2026-12-17."""
    from camp.data import agenda

    data = agenda.load()
    event = agenda.find_event(data, event_id)
    if not event:
        raise SystemExit(f"没有 id={event_id} 的日程")

    changed = []
    if undo:
        event.pop("skip_weeks", None)
        event.pop("skip_dates", None)
        event.pop("paused", None)
        changed.append("清除跳过")
    if week:
        weeks = [int(x) for x in week.replace("，", ",").split(",") if x.strip().isdigit()]
        if not weeks:
            raise SystemExit("周次格式错误, 例: 16 或 16,17")
        agenda.skip_weeks(event, weeks)
        changed.append(f"跳过第 {','.join(map(str, weeks))} 周")
    if day:
        dates = [d.strip() for d in day.replace("，", ",").split(",") if d.strip()]
        agenda.skip_dates(event, dates)
        changed.append(f"跳过 {','.join(dates)}")
    if pause:
        agenda.set_paused(event, True)
        changed.append("暂停")
    if resume:
        agenda.set_paused(event, False)
        changed.append("恢复")
    if not changed:
        console.print("没有要改的字段")
        return
    agenda.save(data)
    console.print(f"已更新 #{event_id} {event.get('title')}: {'; '.join(changed)}")
    if event.get("skip_weeks"):
        console.print(f"  跳过周次: {event['skip_weeks']}")
    if event.get("skip_dates"):
        console.print(f"  跳过日期: {event['skip_dates']}")
    if event.get("paused"):
        console.print("  状态: 已暂停")
    _auto_sync_calendar(event.get("date"))


@cal_app.command("export")
def cal_export(
    day: str = typer.Option(None, "--date", "-d", help="起始日期 YYYY-MM-DD, 默认今天"),
    days: int = typer.Option(1, "--days", "-n", help="导出天数, 默认 1 天"),
    out: str = typer.Option(None, "--out", help="输出目录, 默认归档到 data/out/schedule"),
    ics: bool = typer.Option(False, "--ics", help="同时导出 .ics 日历文件"),
    send: bool = typer.Option(False, "--send", help="导出后发到 QQ 邮箱"),
) -> None:
    """导出手动日程 Markdown, 可选 .ics 和邮件发送."""
    from datetime import date, datetime, timedelta

    from camp.data import agenda
    from camp.output import exporter

    try:
        start = datetime.strptime(day, "%Y-%m-%d").date() if day else date.today()
    except ValueError:
        raise SystemExit("日期格式应为 YYYY-MM-DD")
    if days < 1:
        raise SystemExit("--days 必须 >= 1")
    data = agenda.load()
    md_path = exporter.export_schedule(data, start, days, out)
    console.print(f"md : {md_path}")
    ics_path = None
    if ics:
        ics_path = exporter.export_schedule_ics(data, start, days, out)
        console.print(f"ics: {ics_path}")
    if send:
        from camp.output import mail

        end = start + timedelta(days=days - 1)
        subject = f"日程 {start:%Y-%m-%d}" if days == 1 else f"日程 {start:%Y-%m-%d}~{end:%Y-%m-%d}"
        try:
            attachments = [md_path] + ([ics_path] if ics_path else [])
            to = mail.send(attachments, subject=subject)
            console.print(f"已发送 -> {to}")
        except Exception as exc:
            console.print(f"[red]发送失败: {exc}[/]")


@cal_app.command("sync")
def cal_sync(
    day: str = typer.Option(None, "--date", "-d", help="起始日期 YYYY-MM-DD, 默认今天"),
    days: int = typer.Option(14, "--days", "-n", help="同步未来多少天的日程, 默认 14 天"),
) -> None:
    """把未来 N 天日程同步到 Radicale 日历和静态 feed.ics."""
    from datetime import date, datetime

    try:
        start = datetime.strptime(day, "%Y-%m-%d").date() if day else date.today()
    except ValueError:
        raise SystemExit("日期格式应为 YYYY-MM-DD")
    if days < 1:
        raise SystemExit("--days 必须 >= 1")
    result, feed_path = _sync_calendar(start, days)
    console.print(f"radicale: {result['collection']} ({result['events']} 个事件, 清理旧事件 {result['removed']} 个)")
    console.print(f"feed: {feed_path}")


@cal_app.command("import")
def cal_import(
    snapshot: bool = typer.Option(False, "--snapshot", help="只用本地抓包快照, 不走网络"),
) -> None:
    """从教务系统导入课表, 覆盖上次导入的课程."""
    from camp.adapters.jwxt import timetable

    use_live = not snapshot and net.tunnel_up() and net.jwxt_reachable() and net.jwxt_session_ok()
    added, removed, source = timetable.import_into_calendar(use_live=use_live)
    ex_added, ex_removed, ex_source = jwxt_exams.import_into_calendar(use_live=use_live)
    label = "实时" if source == "live" else "本地快照"
    ex_label = {"live": "实时", "cache": "考试缓存", "none": "无缓存"}.get(ex_source, ex_source)
    console.print(f"课表({label}): 新增 {added} 条, 覆盖旧课程 {removed} 条")
    console.print(f"考试({ex_label}): 新增 {ex_added} 条, 覆盖旧考试 {ex_removed} 条")
    _auto_sync_calendar()


# ---------------------------------------------------------------- 学习通


@cx_app.command("login")
def cx_login_cmd(
    headed: bool = typer.Option(False, "--headed", help="显示浏览器窗口"),
) -> None:
    """学习通登录 (手机号 + 密码)."""
    from camp.access.login.chaoxing import login

    ok = login(headed=headed)
    raise SystemExit(0 if ok else 1)


@cx_app.command("list")
def cx_list_cmd() -> None:
    """抓学习通待办作业."""
    from camp.adapters.chaoxing import tasks

    try:
        rows = tasks.collect()
    except tasks.NeedsLogin as exc:
        raise SystemExit(f"{exc}")
    if not rows:
        console.print("没有待办作业")
        return
    for row in rows:
        console.print(f"{row['course']:<16} {row['title']:<24} {row['status']}")


# ---------------------------------------------------------------- 对分易


@dfn_app.command("login")
def dfn_login_cmd(
    headed: bool = typer.Option(False, "--headed", help="显示浏览器窗口"),
) -> None:
    """对分易登录 (手机号 + 密码)."""
    from camp.access.login.duifene import login

    ok = login(headed=headed)
    raise SystemExit(0 if ok else 1)


@dfn_app.command("list")
def dfn_list_cmd() -> None:
    """抓对分易各课程未交作业."""
    from camp.adapters.duifene import tasks

    try:
        rows = tasks.collect()
    except tasks.NeedsLogin as exc:
        raise SystemExit(f"{exc}")
    pending = [r for r in rows if not r.get("submitted")]
    for row in pending:
        console.print(f"{row['course']:<24} {row['title']:<28} 截止 {row['due'] or '?'}")
    if not pending:
        console.print(f"没有未交作业 (共 {len(rows)} 条已交)")


# ---------------------------------------------------------------- 学堂在线


@xtx_app.command("login")
def xtx_login_cmd(
    headed: bool = typer.Option(True, "--headed/--headless", help="显示浏览器窗口"),
    timeout: int = typer.Option(600, "--timeout", "-t", help="等待登录完成的秒数"),
) -> None:
    """学堂在线登录: 自动填手机号密码, 滑块你拖."""
    from camp.access.login.xuetangx import login

    ok = login(headed=headed, timeout=timeout)
    raise SystemExit(0 if ok else 1)


@xtx_app.command("list")
def xtx_list_cmd() -> None:
    """抓学堂在线课程里未完成的作业和考试."""
    from camp.adapters.xuetangx import tasks

    try:
        rows = tasks.collect()
    except tasks.NeedsLogin as exc:
        raise SystemExit(f"{exc}")
    if not rows:
        console.print("没有未完成的作业或考试")
        return
    for row in rows:
        console.print(f"{row['course']:<24} {row['title'][:30]:<32} {row['status']}")


# ---------------------------------------------------------------- 课表


def _week_extras(monday) -> list[dict]:
    """取出这一周里手动添加的一次性安排 (工程训练 / 答辩等)."""
    from datetime import timedelta

    from camp.data import agenda

    data = agenda.load()
    out = []
    for offset in range(7):
        day = monday + timedelta(days=offset)
        for event in agenda.events_on(data, day):
            if event.get("source") != "manual":
                continue
            out.append(
                {
                    "weekday": offset + 1,
                    "start": event.get("start") or "",
                    "end": event.get("end") or "",
                    "title": event.get("title"),
                    "place": event.get("place"),
                    "teacher": event.get("teacher"),
                    "time": (
                        f"{event['start']}-{event['end']}"
                        if event.get("start") and event.get("end")
                        else ""
                    ),
                }
            )
    return out


def _apply_calendar_marks(theory: list[dict], week: int | None = None, monday=None) -> list[dict]:
    """日历里的 paused / skip_weeks / skip_dates 也要作用到课表 (教务数据不走 calendar)."""
    from datetime import timedelta

    from camp.data import agenda

    data = agenda.load()
    paused = {e.get("title") for e in data["events"] if e.get("paused")}
    skip = set()
    for event in data["events"]:
        if week and week in (event.get("skip_weeks") or []):
            skip.add(event.get("title"))
        if monday and event.get("skip_dates"):
            for offset in range(7):
                day = (monday + timedelta(days=offset)).isoformat()
                if day in event["skip_dates"]:
                    skip.add(event.get("title"))
    marks = paused | skip
    if not marks:
        return theory
    return [r for r in theory if not any(m and m in (r.get("kcmc") or "") for m in marks)]


@app.command("kb")
def kb_cmd(
    out: str = typer.Option(None, "--out", help="导出目录, 默认桌面"),
    week: int = typer.Option(None, "--week", "-w", help="只看第 N 周, 不填为整学期"),
    layout: str = typer.Option("v", "--layout", "-l", help="v 竖版 (默认) / h 横版"),
    export: bool = typer.Option(True, "--export/--no-export", help="是否导出 Markdown"),
    send: bool = typer.Option(False, "--send", help="生成后发到 QQ 邮箱"),
) -> None:
    """学期课表: 教务理论课 + 实践教学实验课, 合并成一张周表."""
    from datetime import date, timedelta
    from pathlib import Path

    from camp.output import grid
    from camp.data import semester
    from camp.adapters.jwxt import timetable
    from camp.adapters.sjjx import labs

    theory = timetable.fetch_from_snapshot() or []
    try:
        theory = timetable.fetch_kb() or theory
    except Exception as exc:
        console.print(f"[dim]教务课表实时拉取失败, 用快照: {type(exc).__name__}[/]")

    lab_rows = labs.fetch()

    if week:
        theory, lab_rows = grid.filter_week(theory, lab_rows, week)
        start = semester.start() + timedelta(days=(week - 1) * 7)
        theory = _apply_calendar_marks(theory, week, start)
        end = start + timedelta(days=6)
        title = f"第 {week} 周课表 · {start:%m-%d} ~ {end:%m-%d}"
        extras = _week_extras(start)
        dates = [f"{(start + timedelta(days=i)):%m-%d}" for i in range(7)]
        pending = [
            f"{e['title']} · {start + timedelta(days=e['weekday'] - 1):%m-%d}"
            for e in extras
            if not e.get("start")
        ]
    else:
        theory = _apply_calendar_marks(theory)
        title = "2026-2027 第一学期课表"
        extras = []
        pending = []
        dates = None

    console.print(f"{title} · 理论课 {len(theory)} 条 · 实验课 {len(lab_rows)} 条")

    if not export:
        if layout == "v":
            md = grid.render_markdown_vertical(theory, lab_rows, title, extras, pending, dates)
        else:
            md = grid.render_markdown(theory, lab_rows, title, extras, pending)
        console.print(md)
        return

    from camp.output.exporter import export_grid

    md_path = export_grid(
        theory,
        lab_rows,
        Path(out).expanduser() if out else None,
        title=title,
        stem=(
            f"第{week}周_{start:%m-%d}_日程_课表"
            if week
            else f"全学期_{date.today():%m-%d}_课表"
        ),
        extras=extras,
        pending=pending,
        layout=layout,
        dates=dates,
        archive_name=(
            f"第{week}周_{start:%m-%d}_日程"
            if week
            else f"全学期_{date.today():%m-%d}_课表"
        ),
    )
    console.print(f"md : {md_path}")
    if send:
        from camp.output import mail

        try:
            to = mail.send([md_path], subject=title)
            console.print(f"已发送 -> {to}")
        except Exception as exc:
            console.print(f"[red]发送失败: {exc}[/]")

# ---------------------------------------------------------------- 实践教学

@sjjx_app.command("notices")
def sjjx_notices_cmd() -> None:
    """实践教学系统: 调停课通知 (需要 aTrust 隧道)."""
    from camp.adapters.sjjx import notices

    try:
        rows = notices.fetch()
    except Exception as exc:
        raise SystemExit(f"拉取失败: {type(exc).__name__}: {str(exc)[:120]}")
    from camp.config import DATA_DIR

    notices.dump(rows, DATA_DIR / "out" / "sjjx" / "notices.json")
    console.print(notices.format_compact(rows))


# ---------------------------------------------------------------- 作业清单


@hw_app.command("list")
def hw_list(
    out: str = typer.Option(None, "--out", help="导出目录, 默认桌面"),
    export: bool = typer.Option(True, "--export/--no-export", help="是否导出 md"),
) -> None:
    """跨平台未完成作业清单, 每条带直达链接."""
    from pathlib import Path

    from camp.processing import homework
    from camp.output.exporter import desktop_dir

    data = homework.collect()
    console.print(homework.format_compact(data))
    path = homework.write(data)
    console.print(f"[dim]{path}[/]")

    if export:
        dest = (Path(out).expanduser() if out else desktop_dir()) / "作业清单.md"
        dest.write_text(homework.render_markdown(data), encoding="utf-8")
        console.print(f"md : {dest}")


@hw_app.command("submit")
def hw_submit(
    url: str = typer.Argument(..., help="做作业页地址, 从作业清单里复制"),
    file: str = typer.Option(..., "--file", "-f", help="要提交的附件"),
    yes: bool = typer.Option(False, "--yes", help="真正提交; 不加则只上传不提交"),
) -> None:
    """U+ 实验作业: 上传附件并提交 (默认 dry-run)."""
    from camp.adapters.uplus import submit as up_submit

    try:
        done = up_submit.submit(url, file, confirm=yes)
    except Exception as exc:
        raise SystemExit(f"提交失败: {type(exc).__name__}: {exc}")
    if not done:
        console.print("dry-run: 只检查了页面和上传控件, 未上传未提交. 确认后加 --yes")


@uplus_app.command("login")
def uplus_login_cmd(
    headed: bool = typer.Option(False, "--headed", help="显示浏览器窗口"),
) -> None:
    """U+ 登录 (学号 + 密码)."""
    from camp.access.login.uplus import login

    ok = login(headed=headed)
    raise SystemExit(0 if ok else 1)


# ---------------------------------------------------------------- probe


@probe_app.command("run")
def probe_run(
    platform: str = typer.Argument(..., help="平台 key, 见 camp platforms"),
    url: str | None = typer.Option(None, "--url", "-u", help="覆盖默认入口"),
    headless: bool = typer.Option(False, "--headless", help="无头模式, 调试用"),
    seconds: int | None = typer.Option(
        None, "--seconds", "-s", help="录 N 秒后自动结束, 不给则手动按 q"
    ),
    doc: bool = typer.Option(False, "--doc", help="同时记录 document 请求 (整页 HTML)"),
    only_json: bool = typer.Option(False, "--only-json", help="只记录 JSON 响应"),
    snapshot: bool = typer.Option(
        True, "--snapshot/--no-snapshot", help="每跳转一个页面自动存 DOM 快照"
    ),
    state: str | None = typer.Option(
        None, "--state", help="注入 cookie 的文件 (storage_state.json 或 cookie 列表)"
    ),
) -> None:
    """打开浏览器, 手动登录并浏览, 自动记录所有 XHR 响应."""
    ensure_dirs()
    out = run_probe(
        platform=platform,
        url=url,
        headless=headless,
        seconds=seconds,
        capture_doc=doc,
        only_json=only_json,
        snapshot=snapshot,
        state=state,
    )

    meta = json.loads((out / "meta.json").read_text(encoding="utf-8"))
    console.print()
    console.print(f"[bold green]录制完成[/] {out}")
    console.print(
        f"请求 {meta['requests']} 个 / JSON {meta['json_requests']} 个 / "
        f"独立 URL {meta['unique_urls']} 个 / 耗时 {meta['elapsed_sec']}s"
    )
    console.print(f"下一步: [cyan]camp probe list {platform}[/]")


@probe_app.command("list")
def probe_list(
    platform: str = typer.Argument(...),
    run_dir: str | None = typer.Option(
        None, "--dir", "-d", help="指定录制目录名, 默认取最近一次"
    ),
    json_only: bool = typer.Option(False, "--only-json", help="只看 JSON 响应"),
) -> None:
    """列出某次录制里抓到的请求."""
    directory = RAW_DIR / platform / run_dir if run_dir else _latest_dir(platform)
    entries = _load_index(directory)

    if json_only:
        entries = [e for e in entries if "json" in (e["content_type"] or "").lower()]

    table = Table(show_header=True, header_style="bold", box=None)
    table.add_column("seq", justify="right", style="cyan", no_wrap=True)
    table.add_column("st", justify="right", no_wrap=True)
    table.add_column("m", no_wrap=True)
    table.add_column("bytes", justify="right", no_wrap=True)
    table.add_column("type", no_wrap=True, style="dim")
    table.add_column("url", overflow="fold")

    for entry in entries:
        status = str(entry["status"])
        style = "green" if status.startswith("2") else "yellow"
        table.add_row(
            str(entry["seq"]),
            Text(status, style=style),
            entry["method"],
            str(entry["bytes"]),
            (entry["content_type"] or "").split(";")[0][:28],
            Text(_short(entry["url"], 110)),
        )

    console.print(f"[dim]{directory}[/]")
    console.print(table)
    console.print(f"共 {len(entries)} 条. 看正文: [cyan]camp probe show {platform} <seq>[/]")


@probe_app.command("show")
def probe_show(
    platform: str = typer.Argument(...),
    seq: int = typer.Argument(..., help="就是 list 里的 seq 列"),
    limit: int = typer.Option(4000, "--limit", help="最多打印多少字符"),
    run_dir: str | None = typer.Option(None, "--dir", "-d"),
) -> None:
    """打印某条请求的响应正文."""
    directory = RAW_DIR / platform / run_dir if run_dir else _latest_dir(platform)
    entries = _load_index(directory)

    hit = next((e for e in entries if e["seq"] == seq), None)
    if hit is None:
        raise SystemExit(f"没找到 seq={seq}")

    console.print(f"[dim]{hit['method']} {hit['status']} {hit['content_type']}[/]")
    console.print(Text(hit["url"], style="cyan"))
    if hit.get("post_data"):
        console.print(f"[dim]POST: {hit['post_data'][:300]}[/]")

    if not hit.get("file"):
        console.print("[yellow]这条太大或没落盘, 正文不可用[/]")
        return

    raw = (directory / hit["file"]).read_text(encoding="utf-8", errors="replace")
    truncated = len(raw) > limit
    console.print()
    console.print(Text(raw[:limit]))

    if truncated:
        console.print()
        console.print(
            f"[dim]... 已截断, 共 {len(raw)} 字符. 完整内容: "
            f"{(directory / hit['file'])}[/]"
        )
