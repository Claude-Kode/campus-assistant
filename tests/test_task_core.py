"""多平台任务层离线测试 (标准库 unittest, 不访问网络/不启动浏览器)."""

from __future__ import annotations

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace

from campus.adapters.uplus.task_adapter import UplusTaskAdapter
from campus.adapters.zhihuishu.task_adapter import ZhihuishuTaskAdapter
from campus.task import scheduler
from campus.task.contracts import (
    CourseListResult,
    CourseRef,
    TaskContext,
    TaskError,
    TaskNeedsLogin,
    TaskRef,
    TaskSnapshot,
    now_iso,
    state_label,
)
from campus.task.registry import available_platforms, get_adapter
from campus.task.runner import cmd_status
from campus.task.selection import candidate_tasks, parse_only, select_course_snapshots
from campus.task.store import is_done_state, read_state, save_snapshot, write_state
from campus.execute.zhihuishu.adapter import ZhihuishuError, ZhihuishuNeedsLogin


class ContractTests(unittest.TestCase):
    def test_all_homework_platforms_registered(self) -> None:
        self.assertEqual(
            available_platforms(),
            ["zhihuishu", "uplus", "chaoxing", "duifene", "xuetangx"],
        )
        for key in available_platforms():
            adapter = get_adapter(key)
            self.assertEqual(adapter.platform, key)
            self.assertTrue(adapter.display_name)
            self.assertTrue(adapter.runnable_kinds)

    def test_zhihuishu_errors_are_task_errors(self) -> None:
        self.assertTrue(issubclass(ZhihuishuError, TaskError))
        self.assertTrue(issubclass(ZhihuishuNeedsLogin, TaskNeedsLogin))
        exc = ZhihuishuNeedsLogin("x")
        self.assertIsInstance(exc, ZhihuishuError)
        self.assertIsInstance(exc, TaskNeedsLogin)

    def test_state_label_matches_legacy_mapping(self) -> None:
        self.assertEqual(state_label(None), "pending")
        for raw in ("starting", "entered_exam", "ai_running", "answering", "entered_page", "running"):
            self.assertEqual(state_label({"status": raw}), "running")
        for raw in ("done", "failed", "not_submitted"):
            self.assertEqual(state_label({"status": raw}), raw)
        self.assertEqual(state_label({"submitted": True}), "done")
        self.assertEqual(state_label({"status": "uploading"}), "uploading")
        self.assertTrue(is_done_state({"status": "done"}))
        self.assertTrue(is_done_state({"submitted": True}))
        self.assertFalse(is_done_state({"status": "failed"}))
        self.assertFalse(is_done_state(None))

    def test_snapshot_roundtrip_preserves_legacy_fields(self) -> None:
        legacy = {
            "platform": "zhihuishu",
            "fetched_at": "2026-12-17T23:00:00",
            "course": {
                "index": 1,
                "name": "课程A",
                "course_id": "100",
                "class_id": "200",
                "teacher": "老师",
                "school": "学校",
                "entry_url": "https://example.test/course",
            },
            "map_uid": "m1",
            "task_page_url": "https://example.test/tasks",
            "total": 2,
            "unfinished": 1,
            "done": 1,
            "actionable": 1,
            "tasks": [
                {
                    "index": 1,
                    "task_id": "t1",
                    "title": "作业一",
                    "task_type": "作业",
                    "task_type_code": 1,
                    "course_id": "100",
                    "class_id": "200",
                    "kind": "homework",
                    "tab": "未完成",
                    "status_text": "去完成",
                    "start_time": "2026-12-01 08:00:00",
                    "end_time": "2026-12-31 23:59:00",
                    "latest_submit_time": "2027-01-10 23:59:00",
                    "exam_id": 11,
                    "exam_test_id": 22,
                    "exam_paper_id": 33,
                    "is_peer_review": False,
                    "actionable": True,
                    "skip_reason": "",
                    "detail_url": "https://example.test/noSubjectExam/100/200/t1",
                },
                {
                    "index": 2,
                    "task_id": "t2",
                    "title": "作业二",
                    "task_type": "作业",
                    "course_id": "100",
                    "class_id": "200",
                    "kind": "other",
                    "tab": "已完成",
                    "status_text": "已完成",
                    "actionable": False,
                    "skip_reason": "已完成",
                    "detail_url": "",
                },
            ],
            "account": {"name": "测试", "student_no": "S1"},
        }
        snap = TaskSnapshot.from_dict("zhihuishu", legacy)
        out = snap.to_dict()
        self.assertEqual(out["platform"], "zhihuishu")
        self.assertEqual(out["map_uid"], "m1")
        self.assertEqual(out["task_page_url"], "https://example.test/tasks")
        self.assertEqual(out["total"], 2)
        self.assertEqual(out["unfinished"], 1)
        self.assertEqual(out["done"], 1)
        self.assertEqual(out["actionable"], 1)
        self.assertEqual(out["account"], legacy["account"])
        self.assertEqual(out["course"], legacy["course"])
        self.assertEqual(out["tasks"], legacy["tasks"])

    def test_course_list_roundtrip(self) -> None:
        data = {
            "platform": "zhihuishu",
            "entry_url": "https://example.test/entry",
            "fetched_at": "2026-12-17T23:00:00",
            "account": {"name": "测试"},
            "courses": [
                {
                    "index": 1,
                    "name": "课程A",
                    "course_id": "100",
                    "class_id": "200",
                    "teacher": "老师",
                    "school": "学校",
                    "entry_url": "https://example.test/course",
                    "source_url": "https://example.test/source",
                }
            ],
        }
        out = CourseListResult.from_dict("zhihuishu", data).to_dict()
        self.assertEqual(out, data)


class SelectionTests(unittest.TestCase):
    def test_parse_only(self) -> None:
        self.assertEqual(parse_only("1, 2，3 4"), {1, 2, 3, 4})
        with self.assertRaises(TaskError) as cm:
            parse_only("1,a")
        self.assertIn("--only 只支持任务序号", str(cm.exception))

    def test_candidate_tasks(self) -> None:
        course = CourseRef("duifene", 1, "课程", course_id="9")
        tasks = [
            TaskRef("duifene", "1", 1, kind="homework", title="a", actionable=True),
            TaskRef("duifene", "2", 2, kind="exam", title="b", actionable=True),
            TaskRef("duifene", "3", 3, kind="homework", title="c", actionable=False, skip_reason="已完成"),
            TaskRef("duifene", "4", 4, kind="other", title="d", actionable=True),
        ]
        snap = TaskSnapshot("duifene", now_iso(), course, tasks)
        picked = candidate_tasks(snap, runnable_kinds=("homework",))
        self.assertEqual([t.task_id for t in picked], ["1"])
        picked = candidate_tasks(snap, only={1, 2}, kind="exam", runnable_kinds=("exam", "homework"))
        self.assertEqual([t.task_id for t in picked], ["2"])

    def test_select_course_snapshots(self) -> None:
        entries = [
            (Path("/tmp/a"), {"index": 1, "name": "概率论", "course_id": "100", "class_id": "200"}, {}),
            (Path("/tmp/b"), {"index": 2, "name": "算法", "course_id": "300", "class_id": "400"}, {}),
        ]
        self.assertEqual(len(select_course_snapshots(entries, "")), 2)
        self.assertEqual([e[0].name for e in select_course_snapshots(entries, "1")], ["a"])
        self.assertEqual([e[0].name for e in select_course_snapshots(entries, "200")], ["a"])
        self.assertEqual([e[0].name for e in select_course_snapshots(entries, "算法")], ["b"])
        self.assertEqual(select_course_snapshots(entries, "不存在"), [])


class ZhihuishuAdapterTests(unittest.TestCase):
    def test_build_job_exam_and_homework(self) -> None:
        adapter = ZhihuishuTaskAdapter()
        course = CourseRef("zhihuishu", 1, "概率论", course_id="100", class_id="200")
        ctx = TaskContext(
            platform="zhihuishu",
            state_file="C:/tmp/state.json",
            account={"name": "张三", "student_no": "S1", "class_name": "1班"},
        )
        run_dir = Path("C:/tmp/course")
        exam = TaskRef(
            "zhihuishu", "t1", 1, kind="exam", title="试卷", entry_url="https://example.test/testDetail/1",
            actionable=True, course_id="100", class_id="200",
        )
        job = adapter.build_job(ctx, course, exam, run_dir)
        self.assertEqual(
            job.cmd,
            [
                sys.executable,
                "-m",
                "campus.execute.zhihuishu.exam_live",
                "--detail-url",
                "https://example.test/testDetail/1",
                "--task-id",
                "t1",
                "--run-dir",
                "C:\\tmp\\course" if sys.platform == "win32" else "C:/tmp/course",
                "--state",
                "C:/tmp/state.json",
            ],
        )
        self.assertEqual(job.env["ZHS_STUDENT_NAME"], "张三")
        self.assertEqual(job.env["ZHS_STUDENT_NO"], "S1")
        self.assertEqual(job.env["ZHS_CLASS_NAME"], "1班")
        self.assertEqual(job.env["ZHS_RUN_DIR"], job.run_dir)

        hw = TaskRef(
            "zhihuishu", "t2", 2, kind="homework", title="小论文", entry_url="https://example.test/noSubjectExam/1",
            actionable=True, course_id="100", class_id="200",
        )
        job2 = adapter.build_job(ctx, course, hw, run_dir)
        self.assertEqual(job2.cmd[1:3], ["-m", "campus.execute.zhihuishu.homework_live"])
        self.assertIn("--title", job2.cmd)
        self.assertIn("小论文", job2.cmd)

    def test_run_dir_keeps_legacy_layout(self) -> None:
        adapter = ZhihuishuTaskAdapter()
        course = CourseRef("zhihuishu", 1, "概率论", course_id="100", class_id="200")
        self.assertEqual(adapter.run_dir(course), adapter.data_root / "100_200")

    def test_build_job_rejects_unknown_kind(self) -> None:
        adapter = ZhihuishuTaskAdapter()
        course = CourseRef("zhihuishu", 1, "课", course_id="1", class_id="2")
        task = TaskRef("zhihuishu", "1", 1, kind="other", title="x")
        with self.assertRaises(TaskError):
            adapter.build_job(TaskContext("zhihuishu"), course, task, Path("C:/tmp"))


class UplusAdapterTests(unittest.TestCase):
    def test_build_job_collect_only(self) -> None:
        adapter = UplusTaskAdapter()
        course = CourseRef("uplus", 1, "计算机系统基础", course_id="course1")
        task = TaskRef(
            "uplus", "pub1", 1, kind="homework", title="第一次作业",
            entry_url="http://example.test/course/workAnswer/course1/pub1/true",
            actionable=True, course_id="course1", extra={"homework_id": "hw1"},
        )
        job = adapter.build_job(TaskContext("uplus"), course, task, Path("C:/tmp/uplus"))
        self.assertEqual(job.cmd[1:3], ["-m", "campus.execute.uplus.homework_live"])
        self.assertIn("--task-id", job.cmd)
        self.assertIn("pub1", job.cmd)
        self.assertIn("--homework-id", job.cmd)
        self.assertIn("hw1", job.cmd)
        self.assertEqual(job.env["PYTHONUTF8"], "1")

    def test_build_job_rejects_unknown_kind(self) -> None:
        adapter = UplusTaskAdapter()
        course = CourseRef("uplus", 1, "课", course_id="c1")
        task = TaskRef("uplus", "1", 1, kind="exam", title="x")
        with self.assertRaises(TaskError):
            adapter.build_job(TaskContext("uplus"), course, task, Path("C:/tmp"))


class SchedulerTests(unittest.TestCase):
    WORKER = (
        "import json, sys, time\n"
        "from pathlib import Path\n"
        "run_dir = Path(sys.argv[1]); tid = sys.argv[2]; mode = sys.argv[3]\n"
        "p = run_dir / f'task_{tid}.json'\n"
        "if mode == 'done':\n"
        "    p.write_text(json.dumps({'status': 'done', 'submitted': True}), encoding='utf-8')\n"
        "elif mode == 'wait':\n"
        "    p.write_text(json.dumps({'status': 'done', 'submitted': True}), encoding='utf-8')\n"
        "    time.sleep(1.2)\n"
        "elif mode == 'slow':\n"
        "    time.sleep(0.2)\n"
        "    p.write_text(json.dumps({'status': 'done', 'submitted': True}), encoding='utf-8')\n"
        "elif mode == 'fail':\n"
        "    sys.exit(1)\n"
    )

    def _make_manifest(self, tmp: Path, jobs: list[tuple[str, str]], concurrency: int = 2) -> Path:
        worker = tmp / "worker.py"
        worker.write_text(self.WORKER, encoding="utf-8")
        run_dir = tmp / "course"
        run_dir.mkdir(parents=True, exist_ok=True)
        manifest = {
            "created_at": now_iso(),
            "run_dir": str(run_dir),
            "course_key": "course",
            "concurrency": concurrency,
            "jobs": [
                {
                    "task_id": tid,
                    "index": i + 1,
                    "kind": "homework",
                    "title": f"任务{tid}",
                    "cmd": [sys.executable, str(worker), str(run_dir), tid, mode],
                    "env": {},
                    "run_dir": str(run_dir),
                }
                for i, (tid, mode) in enumerate(jobs)
            ],
        }
        path = tmp / "dispatch_manifest.json"
        path.write_text(json.dumps(manifest, ensure_ascii=False), encoding="utf-8")
        return path

    def test_dispatch_done_and_rotation_and_runner_generated_failure(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            manifest = self._make_manifest(tmp, [("1", "done"), ("2", "fail"), ("3", "done")], concurrency=2)
            run_dir = tmp / "course"
            # 预置旧状态, 验证轮转到 .prev.json
            write_state(run_dir / "task_1.json", {"status": "failed", "error": "old"})
            rc = scheduler.dispatch_loop(manifest)
            self.assertEqual(rc, 0)
            dispatch = read_state(run_dir / "dispatch.json")
            self.assertEqual(dispatch["status"], "finished")
            self.assertEqual(dispatch["pending"], [])
            self.assertEqual(dispatch["running"], {})
            self.assertEqual(set(dispatch["finished"].keys()), {"1", "2", "3"})
            self.assertEqual(dispatch["finished"]["1"]["status"], "done")
            self.assertEqual(dispatch["finished"]["2"]["status"], "failed")
            self.assertTrue((run_dir / "task_1.prev.json").exists())
            st2 = read_state(run_dir / "task_2.json")
            self.assertEqual(st2["status"], "failed")
            self.assertTrue(st2.get("runner_generated"))
            self.assertIn("worker 退出码 1", st2["error"])

    def test_terminal_state_frees_slot_and_records_waiting(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            manifest = self._make_manifest(tmp, [("1", "wait"), ("2", "slow")], concurrency=1)
            rc = scheduler.dispatch_loop(manifest)
            self.assertEqual(rc, 0)
            dispatch = read_state(tmp / "course" / "dispatch.json")
            self.assertEqual(dispatch["status"], "finished")
            self.assertIn("1", dispatch["waiting"])
            self.assertEqual(dispatch["finished"]["1"]["status"], "done")
            self.assertEqual(dispatch["finished"]["2"]["status"], "done")
            self.assertEqual(dispatch["running"], {})
            # 第二个任务没有被等待 .stop 的任务阻塞
            self.assertTrue((tmp / "course" / "task_2.json").exists())
            # 等仍在等待的 worker 自行退出, 释放日志句柄后临时目录才能清理
            import time as _time

            _time.sleep(0.6)


class StatusOutputTests(unittest.TestCase):
    def test_status_reads_snapshot_and_dispatch_without_network(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            course_dir = root / "100_200"
            course = CourseRef("zhihuishu", 1, "概率论", course_id="100", class_id="200")
            tasks = [
                TaskRef("zhihuishu", "t1", 1, kind="homework", title="作业一", actionable=True,
                        tab="未完成", task_type="作业", course_id="100", class_id="200"),
                TaskRef("zhihuishu", "t2", 2, kind="exam", title="试卷一", actionable=True,
                        tab="未完成", task_type="考试", course_id="100", class_id="200"),
            ]
            snap = TaskSnapshot("zhihuishu", now_iso(), course, tasks, extra={"account": {"name": "测试"}})
            save_snapshot(course_dir / "tasks.json", snap.to_dict())
            write_state(course_dir / "task_t1.json", {
                "status": "done", "submitted": True, "finished_at": "2026-12-17T23:00:00",
                "updated_at": "2026-12-17T23:00:00",
            })
            write_state(course_dir / "dispatch.json", {
                "status": "finished", "pid": 1, "concurrency": 2,
                "started_at": "2026-12-17T22:59:00", "updated_at": "2026-12-17T23:00:00",
                "finished_at": "2026-12-17T23:00:00", "pending": [], "running": {}, "waiting": {},
            })
            adapter = SimpleNamespace(platform="zhihuishu", display_name="智慧树", data_root=root)
            args = SimpleNamespace(adapter=adapter, course="", all=False, json=True, command_name="campus zhs-auto")
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cmd_status(args)
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(len(payload), 1)
            item = payload[0]
            self.assertEqual(item["total"], 2)
            self.assertEqual(item["counts"], {"done": 1, "failed": 0, "running": 0, "pending": 1, "other": 0})
            self.assertEqual(item["tasks"][0]["status"], "done")
            self.assertTrue(item["tasks"][0]["submitted"])
            self.assertEqual(item["tasks"][1]["status"], "pending")
            self.assertEqual(item["dispatch"]["pending_count"], 0)
            self.assertEqual(item["course"]["name"], "概率论")


if __name__ == "__main__":
    unittest.main()
