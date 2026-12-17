"""平台无关的异步任务调度器.

manifest 与 dispatch.json 的字段结构保持旧智慧树 runner 完全一致:
    - dispatch_manifest.json: created_at, run_dir, course_key, concurrency, jobs[]
    - dispatch.json: pid, status, started_at, updated_at, concurrency,
      pending, running, waiting, finished
worker 状态仍以 run_dir/task_<task_id>.json 为准, 终态为 done/failed/not_submitted.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from campus.config import ROOT
from campus.solve.cache import atomic_write_json
from campus.task.contracts import now_iso
from campus.task.store import read_state, state_label


def spawn_dispatcher(manifest_path: Path, run_dir: Path) -> int:
    """启动后台调度器进程并立即返回 PID; 调度器负责按并发上限拉起子任务."""
    log_path = run_dir / "dispatcher.log"
    out_fh = log_path.open("ab")
    cmd = [
        sys.executable,
        "-m",
        "campus.task.scheduler",
        "--manifest",
        str(manifest_path),
    ]
    kwargs: dict[str, Any] = {
        "cwd": str(ROOT),
        "stdin": subprocess.DEVNULL,
        "stdout": out_fh,
        "stderr": out_fh,
        "close_fds": True,
    }
    if os.name == "nt":
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    try:
        proc = subprocess.Popen(cmd, **kwargs)
        return int(proc.pid)
    finally:
        out_fh.close()


def dispatch_loop(manifest_path: str | Path) -> int:
    """异步调度器主循环: 维护 pending/running/waiting, 按并发上限启动 worker.

    任务状态以 worker 写的 task_<id>.json 为准. worker 写入终态 (done/failed/
    not_submitted) 后立即释放并发槽; 如果它还在等 .stop 文件 (失败但保留页面),
    只记录到 waiting, 不再阻塞后续任务.
    """
    manifest = json.loads(Path(manifest_path).read_text(encoding="utf-8"))
    course_dir = Path(manifest.get("run_dir") or Path(manifest_path).parent)
    dispatch_file = course_dir / "dispatch.json"
    jobs = {str(j["task_id"]): j for j in (manifest.get("jobs") or [])}
    order = [str(j["task_id"]) for j in (manifest.get("jobs") or [])]
    concurrency = max(1, int(manifest.get("concurrency") or 3))

    state: dict[str, Any] = {
        "pid": os.getpid(),
        "status": "running",
        "started_at": now_iso(),
        "updated_at": now_iso(),
        "concurrency": concurrency,
        "pending": list(order),
        "running": {},
        "waiting": {},
        "finished": {},
    }
    atomic_write_json(dispatch_file, state)

    pending = list(order)
    active: dict[str, dict[str, Any]] = {}
    zombies: dict[str, subprocess.Popen] = {}

    def close_logs(info: dict[str, Any]) -> None:
        for key in ("out", "err"):
            fh = info.get(key)
            if fh is not None:
                try:
                    fh.close()
                except Exception:
                    pass

    while pending or active:
        for tid in list(active):
            info = active[tid]
            proc: subprocess.Popen = info["proc"]
            task_state_file = course_dir / f"task_{tid}.json"
            st = read_state(task_state_file)
            label = state_label(st)
            rc = proc.poll()
            if label in ("done", "failed", "not_submitted"):
                finished_at = str((st or {}).get("finished_at") or (st or {}).get("updated_at") or now_iso())
                state["finished"][tid] = {
                    "status": label,
                    "finished_at": finished_at,
                    "exit_code": rc,
                    "task_index": info.get("index"),
                }
                close_logs(info)
                if rc is None:
                    state["waiting"][tid] = {
                        "pid": proc.pid,
                        "state": label,
                        "recorded_at": now_iso(),
                    }
                    zombies[tid] = proc
                else:
                    try:
                        proc.wait(timeout=1)
                    except Exception:
                        pass
                state["running"].pop(tid, None)
                active.pop(tid, None)
            elif rc is not None:
                # 进程退出但没有写终态: 生成一个失败状态, 避免进度查询显示 pending
                if not st or state_label(st) not in ("done", "failed", "not_submitted"):
                    fail_state = dict(st or {})
                    fail_state.update({
                        "status": "failed" if rc != 0 else "done",
                        "error": fail_state.get("error") or f"worker 退出码 {rc}",
                        "updated_at": now_iso(),
                        "finished_at": now_iso(),
                        "runner_generated": True,
                    })
                    try:
                        atomic_write_json(task_state_file, fail_state)
                    except Exception:
                        pass
                    label = fail_state["status"]
                state["finished"][tid] = {
                    "status": label,
                    "finished_at": now_iso(),
                    "exit_code": rc,
                    "task_index": info.get("index"),
                }
                close_logs(info)
                state["running"].pop(tid, None)
                active.pop(tid, None)
            else:
                item = state["running"].setdefault(tid, {})
                item["pid"] = proc.pid
                item["updated_at"] = now_iso()
                item["task_index"] = info.get("index")

        while pending and len(active) < concurrency:
            tid = pending.pop(0)
            if tid in state["finished"] or tid in state["waiting"]:
                continue
            job = jobs[tid]
            task_state_file = course_dir / f"task_{tid}.json"
            if task_state_file.exists():
                try:
                    task_state_file.replace(course_dir / f"task_{tid}.prev.json")
                except Exception:
                    pass
            out_fh = (course_dir / f"task_{tid}.worker.log").open("w", encoding="utf-8")
            err_fh = (course_dir / f"task_{tid}.err.log").open("w", encoding="utf-8")
            env = dict(os.environ)
            env.update({str(k): str(v) for k, v in (job.get("env") or {}).items()})
            try:
                proc = subprocess.Popen(
                    job["cmd"],
                    cwd=str(ROOT),
                    env=env,
                    stdin=subprocess.DEVNULL,
                    stdout=out_fh,
                    stderr=err_fh,
                )
            except Exception as exc:
                out_fh.close()
                err_fh.close()
                fail_state = {
                    "status": "failed",
                    "error": f"启动 worker 失败: {type(exc).__name__}: {exc}",
                    "updated_at": now_iso(),
                    "finished_at": now_iso(),
                    "runner_generated": True,
                }
                atomic_write_json(task_state_file, fail_state)
                state["finished"][tid] = {
                    "status": "failed",
                    "finished_at": fail_state["finished_at"],
                    "exit_code": -1,
                    "task_index": job.get("index"),
                }
                continue
            active[tid] = {
                "proc": proc,
                "out": out_fh,
                "err": err_fh,
                "index": job.get("index"),
            }
            state["running"][tid] = {
                "pid": proc.pid,
                "started_at": now_iso(),
                "updated_at": now_iso(),
                "task_index": job.get("index"),
            }

        state["pending"] = list(pending)
        state["updated_at"] = now_iso()
        atomic_write_json(dispatch_file, state)
        if pending or active:
            time.sleep(0.5)

    state["status"] = "finished"
    state["finished_at"] = now_iso()
    state["updated_at"] = state["finished_at"]
    atomic_write_json(dispatch_file, state)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="campus 多平台异步任务调度器")
    parser.add_argument("--manifest", required=True)
    args = parser.parse_args(argv)
    return dispatch_loop(args.manifest)


if __name__ == "__main__":
    raise SystemExit(main())
