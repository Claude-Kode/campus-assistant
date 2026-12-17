"""浏览器交互核验: 每个平台弹出科目选择页, 选课后自动点开具体作业内容.

用法:
    campus task verify --platform duifene --timeout 600
    campus task verify --all --timeout 600
    python -m campus.task.verify --platform zhihuishu --timeout 600
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys

from campus.config import ROOT
from campus.task.contracts import TaskContext, TaskError, TaskNeedsLogin
from campus.task.registry import available_platforms, get_adapter


def run_single(platform: str, timeout: float, state_file: str = "") -> int:
    try:
        adapter = get_adapter(platform)
        ctx = TaskContext(platform=adapter.platform, state_file=state_file, headed=True)
        result = adapter.verify_interactive(ctx, timeout)
        print(f"[核验结果] {adapter.display_name}: {json.dumps(result, ensure_ascii=False)}", flush=True)
        return 0 if result.get("status") in ("opened", "no_homework", "list_only") else 1
    except TaskNeedsLogin as exc:
        print(f"[{platform}] 登录态错误: {exc}", flush=True)
        return 2
    except TaskError as exc:
        print(f"[{platform}] 平台错误: {exc}", flush=True)
        return 2
    except Exception as exc:
        print(f"[{platform}] 核验异常: {type(exc).__name__}: {exc}", flush=True)
        return 3


def spawn_all(timeout: float) -> int:
    """每个平台独立子进程同时打开一个核验窗口, 互不阻塞."""
    platforms = available_platforms()
    env = dict(os.environ, PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    procs: dict[str, subprocess.Popen] = {}
    for key in platforms:
        cmd = [
            sys.executable,
            "-m",
            "campus.task.verify",
            "--platform",
            key,
            "--timeout",
            str(timeout),
        ]
        procs[key] = subprocess.Popen(cmd, cwd=str(ROOT), env=env)
    print(
        f"[verify] 已同时启动 {len(procs)} 个平台核验窗口: {', '.join(platforms)}\n"
        f"  每个窗口请先点击一门科目/课程, 脚本会自动点开第一个具体作业/任务内容;\n"
        f"  核验完成后直接关闭浏览器窗口. 最长保留 {int(timeout)} 秒.",
        flush=True,
    )
    codes: dict[str, int] = {}
    for key, proc in procs.items():
        codes[key] = proc.wait()
    print("[verify] 全部核验窗口已关闭: " + ", ".join(f"{k}={v}" for k, v in codes.items()), flush=True)
    return 0 if any(v == 0 for v in codes.values()) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="campus 浏览器交互核验")
    parser.add_argument("--platform", required=True)
    parser.add_argument("--timeout", type=float, default=900.0)
    parser.add_argument("--state", default="")
    args = parser.parse_args(argv)
    return run_single(args.platform, args.timeout, args.state)


if __name__ == "__main__":
    raise SystemExit(main())
