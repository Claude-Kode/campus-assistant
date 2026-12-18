"""平台无关任务命令行流程.

负责 courses / tasks / run / status / _dispatch 的通用编排与输出,
平台特有行为全部委托给 PlatformTaskAdapter.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from camp.solve.cache import atomic_write_json
from camp.task import artifacts, scheduler
from camp.task.contracts import (
    CourseListResult,
    CourseRef,
    PlatformTaskAdapter,
    TaskContext,
    TaskError,
    TaskNeedsLogin,
    TaskRef,
    TaskSnapshot,
    now_iso,
)
from camp.task.selection import (
    candidate_tasks,
    parse_only,
    select_course_snapshots,
)
from camp.task.store import (
    dispatch_path,
    is_done_state,
    load_snapshot,
    read_state,
    save_snapshot,
    state_label,
    task_state_path,
)

DEFAULT_PLATFORM = "zhihuishu"


def _extract_platform(argv: list[str], default: str = DEFAULT_PLATFORM) -> tuple[str, list[str]]:
    """从任意位置提取 --platform P / --platform=P, 返回 (platform, 去掉该参数后的 argv)."""
    platform = default
    rest: list[str] = []
    i = 0
    while i < len(argv):
        token = argv[i]
        if token == "--platform" and i + 1 < len(argv):
            platform = argv[i + 1]
            i += 2
            continue
        if token.startswith("--platform="):
            platform = token.split("=", 1)[1]
            i += 1
            continue
        rest.append(token)
        i += 1
    return platform, rest


def print_courses(adapter: PlatformTaskAdapter, data: CourseListResult) -> None:
    account = data.account or {}
    name = account.get("name") or "-"
    student_no = account.get("student_no") or "-"
    print(f"平台: {adapter.display_name}  账号: {name}  学号: {student_no}")
    print(f"入口: {data.entry_url}  抓取时间: {data.fetched_at}")
    courses = data.courses
    if not courses:
        print("没有发现课程")
        return
    for c in courses:
        extra = " ".join(x for x in (c.teacher or "", c.school or "") if x)
        ids: list[str] = []
        if c.course_id:
            ids.append(f"courseId={c.course_id}")
        if c.class_id:
            ids.append(f"classId={c.class_id}")
        if not ids:
            ids.append("courseId= classId=")
        line = f"[{c.index}] {c.name} | {' '.join(ids)} {extra}"
        print(line.rstrip())


def cmd_courses(args: argparse.Namespace) -> int:
    adapter: PlatformTaskAdapter = args.adapter
    ctx = _context(adapter, args)
    data = adapter.list_courses(ctx)
    save_snapshot(adapter.data_root / "courses.json", data.to_dict())
    if args.json:
        print(json.dumps(data.to_dict(), ensure_ascii=False, indent=2))
    else:
        print_courses(adapter, data)
    return 0


def _context(adapter: PlatformTaskAdapter, args: argparse.Namespace) -> TaskContext:
    return TaskContext(
        platform=adapter.platform,
        state_file=str(getattr(args, "state", "") or ""),
        headed=bool(getattr(args, "headed", False)),
    )


def discover_for_courses(
    adapter: PlatformTaskAdapter,
    ctx: TaskContext,
    course_selector: str,
) -> list[tuple[CourseRef, TaskSnapshot]]:
    course_data = adapter.list_courses(ctx)
    save_snapshot(adapter.data_root / "courses.json", course_data.to_dict())
    selected = adapter.select_courses(course_data.courses, course_selector)
    results: list[tuple[CourseRef, TaskSnapshot]] = []
    for course in selected:
        print(f"[发现任务] 课程 {course.index}: {course.name} ...")
        snapshot = adapter.list_tasks(ctx, course)
        snapshot.extra["account"] = dict(course_data.account or {})
        snap_path = adapter.run_dir(course) / "tasks.json"
        save_snapshot(snap_path, snapshot.to_dict())
        results.append((course, snapshot))
        print(
            f"[完成] 课程 {course.index} {course.name} | "
            f"任务总计={snapshot.total} 未完成={snapshot.unfinished} "
            f"已完成={snapshot.done} 可执行={snapshot.actionable} | 快照={snap_path}"
        )
    return results


def print_tasks(course: CourseRef, snapshot: TaskSnapshot, show_all: bool = False) -> None:
    print(f"\n=== 课程 {course.index}: {course.name} ===")
    print(
        f"courseId={course.course_id} classId={course.class_id} "
        f"mapUid={snapshot.extra.get('map_uid') or '-'} "
        f"总计={snapshot.total} 未完成={snapshot.unfinished} "
        f"已完成={snapshot.done} 可执行={snapshot.actionable}"
    )
    for task in snapshot.tasks:
        if not show_all and not task.actionable and task.tab != "未完成":
            continue
        flags: list[str] = []
        flags.append("可执行" if task.actionable else (task.skip_reason or "不可执行"))
        if task.kind and task.kind != "other":
            flags.append(task.kind)
        print(
            f"  [{task.index:>3}] {task.tab} {task.task_type} "
            f"{' | '.join(flags)} | {task.title}"
        )


def cmd_tasks(args: argparse.Namespace) -> int:
    adapter: PlatformTaskAdapter = args.adapter
    ctx = _context(adapter, args)
    results = discover_for_courses(adapter, ctx, args.course)
    if args.json:
        print(json.dumps([snap.to_dict() for _, snap in results], ensure_ascii=False, indent=2))
        return 0
    for course, snapshot in results:
        print_tasks(course, snapshot, show_all=args.all)
    return 0


def _load_or_discover_for_run(
    adapter: PlatformTaskAdapter,
    ctx: TaskContext,
    course_selector: str,
    use_cache: bool,
) -> list[tuple[CourseRef, TaskSnapshot]]:
    if not use_cache:
        return discover_for_courses(adapter, ctx, course_selector)
    course_data = adapter.list_courses(ctx)
    save_snapshot(adapter.data_root / "courses.json", course_data.to_dict())
    selected = adapter.select_courses(course_data.courses, course_selector)
    results: list[tuple[CourseRef, TaskSnapshot]] = []
    for course in selected:
        snap_dict = load_snapshot(adapter.run_dir(course) / "tasks.json")
        if snap_dict:
            snap = TaskSnapshot.from_dict(adapter.platform, snap_dict)
        else:
            print(f"[警告] 课程 {course.index} 没有任务快照, 重新发现")
            snap = adapter.list_tasks(ctx, course)
            snap.extra["account"] = dict(course_data.account or {})
            save_snapshot(adapter.run_dir(course) / "tasks.json", snap.to_dict())
        results.append((course, snap))
    return results


def _artifact_decision(args: argparse.Namespace, task: TaskRef) -> bool | None:
    if getattr(args, "keep_artifacts", False):
        return True
    if getattr(args, "discard_artifacts", False):
        return False
    return artifacts.decide_keep_artifacts(task)


def _ask_keep_artifacts(course: CourseRef, task: TaskRef, target: Path) -> bool:
    prompt = (
        f"[产物] 任务 [{course.name}] {task.title} 是否保留过程产物到 "
        f"{target}? [y/N]: "
    )
    try:
        answer = input(prompt)
    except (EOFError, KeyboardInterrupt):
        return False
    return answer.strip().lower() in ("y", "yes", "1", "是", "保留", "true")


def cmd_run(args: argparse.Namespace) -> int:
    adapter: PlatformTaskAdapter = args.adapter
    ctx = _context(adapter, args)
    results = _load_or_discover_for_run(adapter, ctx, args.course, bool(args.use_cache))
    only = parse_only(args.only)
    selected_tasks: list[tuple[CourseRef, TaskRef]] = []
    for course, snapshot in results:
        print_tasks(course, snapshot, show_all=False)
        candidates: list[tuple[CourseRef, TaskRef]] = []
        for task in candidate_tasks(
            snapshot,
            only=only,
            kind=args.kind,
            runnable_kinds=adapter.runnable_kinds,
        ):
            if not adapter.validate_task_scope(course, task):
                print(f"[跳过] 任务 {task.task_id} 课程归属校验失败: {task.title}")
                continue
            candidates.append((course, task))
        if args.limit and args.limit > 0:
            candidates = candidates[: args.limit]
        selected_tasks.extend(candidates)

    if not selected_tasks:
        print("\n没有符合条件的可执行任务 (可能任务已完成, 已过期, 或不在 --only/--kind 范围内).")
        return 0

    print(f"\n本次选中的可执行任务共 {len(selected_tasks)} 个:")
    for course, task in selected_tasks:
        line = (
            f"  课程{course.index} [{task.index}] {task.kind} "
            f"taskId={task.task_id} {task.title}"
        )
        decision = _artifact_decision(args, task)
        if decision is True:
            line += f" | 保留产物 -> {artifacts.preview_assignment_dir(course, task)}"
        elif decision is None:
            line += " | 产物保留待确认"
        print(line)
    if args.dry_run:
        print("dry-run 模式, 未实际执行任务.")
        return 0

    account: dict[str, Any] = {}
    if results:
        account = dict(results[0][1].extra.get("account") or {})
    run_ctx = TaskContext(
        platform=adapter.platform,
        state_file=str(args.state or ""),
        headed=bool(args.headed),
        account=account,
    )

    grouped: dict[Path, list[dict[str, Any]]] = {}
    skipped_done = 0
    for course, task in selected_tasks:
        run_dir = adapter.run_dir(course)
        run_dir.mkdir(parents=True, exist_ok=True)
        task_id = str(task.task_id or "")
        if not getattr(args, "fresh", False):
            prev_state = read_state(task_state_path(run_dir, task_id))
            if is_done_state(prev_state):
                print(f"[跳过] 已完成 taskId={task_id} [{task.index}] {task.title}")
                skipped_done += 1
                continue
        decision = _artifact_decision(args, task)
        if decision is None:
            decision = _ask_keep_artifacts(
                course, task, artifacts.preview_assignment_dir(course, task)
            )
        job = adapter.build_job(run_ctx, course, task, run_dir)
        workspace = artifacts.apply_artifact_decision(job, course, task, bool(decision))
        if workspace is not None:
            print(f"[产物] taskId={task_id} 过程产物目录: {workspace}")
        grouped.setdefault(run_dir, []).append(job.to_dict())

    if not grouped:
        print(f"\n没有需要执行的任务 (跳过已完成 {skipped_done} 个).")
        return 0

    concurrency = max(1, int(args.concurrency or 3))
    total_jobs = sum(len(v) for v in grouped.values())
    if getattr(args, "wait", False):
        print(f"开始前台执行 {total_jobs} 个任务, 并发上限={concurrency}")
    else:
        print(f"已提交异步调度: {total_jobs} 个任务, 并发上限={concurrency} (跳过已完成 {skipped_done} 个)")
    failed_groups = 0
    for run_dir_key, jobs in grouped.items():
        course_key = run_dir_key.name
        manifest_path = run_dir_key / "dispatch_manifest.json"
        atomic_write_json(manifest_path, {
            "created_at": now_iso(),
            "run_dir": str(run_dir_key),
            "course_key": course_key,
            "concurrency": min(concurrency, max(1, len(jobs))),
            "jobs": jobs,
        })
        if getattr(args, "wait", False):
            rc = scheduler.dispatch_loop(manifest_path)
            if rc != 0:
                failed_groups += 1
            print(f"[结束] {course_key} 执行结束, 用 status 查看各任务结果")
        else:
            pid = scheduler.spawn_dispatcher(manifest_path, run_dir_key)
            print(
                f"[后台] {course_key} 已启动调度器 pid={pid}, 任务数={len(jobs)}, "
                f"并发={min(concurrency, max(1, len(jobs)))}"
            )
    if getattr(args, "wait", False):
        return 0 if failed_groups == 0 else 1
    command_name = getattr(args, "command_name", f"camp task --platform {adapter.platform}")
    print(f"查看进度: uv run {command_name} status --course <课程序号>")
    return 0


def snapshot_courses(adapter: PlatformTaskAdapter) -> list[tuple[Path, dict[str, Any], dict[str, Any]]]:
    result: list[tuple[Path, dict[str, Any], dict[str, Any]]] = []
    if not adapter.data_root.exists():
        return result
    for snap_path in sorted(adapter.data_root.glob("*/tasks.json")):
        snap = load_snapshot(snap_path)
        if not snap:
            continue
        course = snap.get("course") or {}
        result.append((snap_path.parent, course, snap))
    return result


def cmd_status(args: argparse.Namespace) -> int:
    adapter: PlatformTaskAdapter = args.adapter
    entries = select_course_snapshots(snapshot_courses(adapter), getattr(args, "course", "") or "")
    command_name = getattr(args, "command_name", f"camp task --platform {adapter.platform}")
    if not entries:
        print(f"没有找到课程任务快照, 请先运行: uv run {command_name} tasks --course N")
        return 1
    payload: list[dict[str, Any]] = []
    exit_code = 0
    for course_dir, course, snap in entries:
        tasks = snap.get("tasks") or []
        if not getattr(args, "all", False):
            tasks = [t for t in tasks if t.get("actionable")]
        rows: list[dict[str, Any]] = []
        counts = {"done": 0, "failed": 0, "running": 0, "pending": 0, "other": 0}
        manifest = load_snapshot(course_dir / "dispatch_manifest.json") or {}
        workspace_by_task = {
            str(job.get("task_id") or ""): str(job.get("workspace_dir") or "")
            for job in (manifest.get("jobs") or [])
            if isinstance(job, dict)
        }
        for task in tasks:
            task_id = str(task.get("task_id") or "")
            state = read_state(task_state_path(course_dir, task_id))
            label = state_label(state)
            if label == "done":
                counts["done"] += 1
            elif label in ("failed", "not_submitted"):
                counts["failed"] += 1
            elif label == "running":
                counts["running"] += 1
            elif label == "pending":
                counts["pending"] += 1
            else:
                counts["other"] += 1
            finished = ""
            if state:
                finished = str(state.get("finished_at") or state.get("updated_at") or "")
            error = str((state or {}).get("error") or "")
            workspace_dir = str(
                (state or {}).get("workspace_dir")
                or workspace_by_task.get(task_id)
                or ""
            )
            rows.append({
                "index": task.get("index"),
                "task_id": task_id,
                "kind": task.get("kind"),
                "title": task.get("title"),
                "status": label,
                "submitted": bool((state or {}).get("submitted")),
                "finished_at": finished,
                "updated_at": str((state or {}).get("updated_at") or ""),
                "error": error,
                "workspace_dir": workspace_dir,
            })
        total = len(rows)
        item = {
            "course_dir": str(course_dir),
            "course": course,
            "total": total,
            "counts": counts,
            "tasks": rows,
        }
        dispatch = read_state(dispatch_path(course_dir))
        if dispatch:
            item["dispatch"] = {
                k: dispatch.get(k)
                for k in ("status", "pid", "concurrency", "started_at", "updated_at", "finished_at")
            }
            item["dispatch"]["pending_count"] = len(dispatch.get("pending") or [])
            item["dispatch"]["running_count"] = len(dispatch.get("running") or {})
            item["dispatch"]["waiting_count"] = len(dispatch.get("waiting") or {})
        payload.append(item)
        if getattr(args, "json", False):
            continue
        print(f"\n=== 课程 {course.get('index')}: {course.get('name')} ===")
        if dispatch:
            print(
                f"调度器: {dispatch.get('status')} pid={dispatch.get('pid')} "
                f"并发={dispatch.get('concurrency')} 队列={len(dispatch.get('pending') or [])} "
                f"运行={len(dispatch.get('running') or {})} 等待人工={len(dispatch.get('waiting') or {})} "
                f"开始={dispatch.get('started_at')} 更新={dispatch.get('updated_at')}"
            )
        print(
            f"进度: {counts['done']}/{total} 完成 | 失败 {counts['failed']} | "
            f"运行中 {counts['running']} | 等待 {counts['pending']} | 其他 {counts['other']} | "
            f"目录: {course_dir}"
        )
        for row in rows:
            flag = row["status"]
            if row["submitted"]:
                flag += "/submitted"
            when = row["finished_at"] or "-"
            line = (
                f"  [{row['index']:>3}] {flag:<18} {row['kind'] or '-':<8} "
                f"{when:<19} {row['title']}"
            )
            if row["workspace_dir"]:
                line += f" | 产物: {row['workspace_dir']}"
            if row["error"]:
                line += f" | {row['error'][:100]}"
            print(line)
        if counts["running"] or counts["pending"]:
            exit_code = 0
    if getattr(args, "json", False):
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    return exit_code


def cmd_dispatch(args: argparse.Namespace) -> int:
    return scheduler.dispatch_loop(args.manifest)


def cmd_verify(args: argparse.Namespace) -> int:
    if getattr(args, "all", False):
        from camp.task.verify import spawn_all

        return spawn_all(args.timeout)
    adapter: PlatformTaskAdapter = args.adapter
    ctx = _context(adapter, args)
    result = adapter.verify_interactive(ctx, args.timeout)
    print(f"[核验结果] {adapter.display_name}: {json.dumps(result, ensure_ascii=False)}", flush=True)
    return 0 if result.get("status") in ("opened", "no_homework", "list_only") else 1


def build_parser(
    adapter: PlatformTaskAdapter,
    *,
    include_platform: bool = False,
    include_verify: bool = True,
    description: str | None = None,
) -> argparse.ArgumentParser:
    if description is None:
        description = f"{adapter.display_name}平台统一入口 (课程发现, 任务爬取, 批量执行)"
    parser = argparse.ArgumentParser(description=description)
    if include_platform:
        parser.add_argument("--platform", default=adapter.platform, help="任务平台 key, 默认 zhihuishu")
    parser.add_argument("--state", default="", help=f"{adapter.display_name}登录态路径, 默认从 camp 配置读取")
    parser.add_argument("--headed", action="store_true", help="显示浏览器窗口")
    sub = parser.add_subparsers(dest="command", required=True)

    p_courses = sub.add_parser("courses", help=f"列出{adapter.display_name}账号下发现的课程")
    p_courses.add_argument("--json", action="store_true", help="输出完整 JSON")
    p_courses.set_defaults(func=cmd_courses)

    p_tasks = sub.add_parser("tasks", help="爬取指定课程的任务并写入课程快照")
    p_tasks.add_argument("--course", required=True, help="课程序号或名称, 例如 1 或 1,2")
    p_tasks.add_argument("--json", action="store_true", help="输出完整 JSON")
    p_tasks.add_argument("--all", action="store_true", help="显示全部任务, 包含已完成历史任务")
    p_tasks.set_defaults(func=cmd_tasks)

    p_status = sub.add_parser("status", help="查看任务进度和完成时间 (读本地快照和执行状态, 不联网)")
    p_status.add_argument("--course", default="", help="课程序号或名称, 默认全部课程")
    p_status.add_argument("--all", action="store_true", help="包含不可执行/已过期任务")
    p_status.add_argument("--json", action="store_true", help="输出完整 JSON")
    p_status.set_defaults(func=cmd_status)

    p_run = sub.add_parser("run", help="发现并执行选中课程的可操作任务")
    p_run.add_argument("--course", required=True, help="课程序号或名称, 例如 1 或 1,2")
    p_run.add_argument("--only", default="", help="在当前课程任务快照中只选指定序号, 例如 2,3")
    p_run.add_argument("--limit", type=int, default=0, help="本次最多执行几个任务")
    p_run.add_argument("--kind", choices=adapter.runnable_kinds or ("exam", "homework"), default="", help="只执行试卷或作业")
    p_run.add_argument("--dry-run", action="store_true", help="只展示将执行的任务, 不真正启动执行器")
    p_run.add_argument("--use-cache", action="store_true", help="尽量使用已有课程任务快照, 不重新发现任务")
    p_run.add_argument("--concurrency", type=int, default=3, help="并发执行任务数, 默认 3")
    p_run.add_argument("--wait", action="store_true", help="前台等待全部完成 (默认后台异步执行, 立即返回)")
    p_run.add_argument("--fresh", action="store_true", help="重新执行已提交过的任务 (默认跳过已完成)")
    artifact_group = p_run.add_mutually_exclusive_group()
    artifact_group.add_argument("--keep-artifacts", action="store_true", help="实验任务保留过程产物到作业目录")
    artifact_group.add_argument("--discard-artifacts", action="store_true", help="实验任务不保留过程产物")
    p_run.set_defaults(func=cmd_run)

    if include_verify:
        p_verify = sub.add_parser("verify", help="浏览器交互核验: 打开科目选择页 -> 点开一个具体作业内容")
        p_verify.add_argument("--all", action="store_true", help="同时打开所有作业平台的核验窗口")
        p_verify.add_argument("--timeout", type=float, default=900.0, help="每个窗口最长保留秒数, 默认 900")
        p_verify.set_defaults(func=cmd_verify)

    p_dispatch = sub.add_parser("_dispatch", help=argparse.SUPPRESS)
    p_dispatch.add_argument("--manifest", required=True)
    p_dispatch.set_defaults(func=cmd_dispatch)
    return parser


def main(
    argv: list[str] | None = None,
    *,
    adapter: PlatformTaskAdapter | None = None,
    include_platform: bool = False,
    include_verify: bool = True,
    description: str | None = None,
    command_name: str | None = None,
    platform: str | None = None,
) -> int:
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    try:
        if adapter is None:
            from camp.task.registry import get_adapter

            if include_platform:
                chosen, raw_argv = _extract_platform(raw_argv, DEFAULT_PLATFORM)
            else:
                chosen = platform or DEFAULT_PLATFORM
            adapter = get_adapter(chosen)
            if command_name is None:
                command_name = f"camp task --platform {adapter.platform}"
        parser = build_parser(
            adapter,
            include_platform=include_platform,
            include_verify=include_verify,
            description=description,
        )
        if include_platform:
            # --platform 已在前置阶段提取, 这里把默认值补回, 避免 argparse 使用内置默认
            args = parser.parse_args(["--platform", adapter.platform, *raw_argv])
        else:
            args = parser.parse_args(raw_argv)
        args.adapter = adapter
        args.command_name = command_name or (
            f"camp task --platform {adapter.platform}" if include_platform else "camp task"
        )
        return int(args.func(args))
    except TaskNeedsLogin as exc:
        print(f"登录态错误: {exc}")
        return 2
    except TaskError as exc:
        print(f"平台错误: {exc}")
        return 2
