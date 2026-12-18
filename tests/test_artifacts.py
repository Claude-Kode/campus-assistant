"""实验类任务过程产物保存逻辑测试."""

from __future__ import annotations

import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from camp import settings
from camp.task import artifacts, runner, scheduler
from camp.task.contracts import (
    CourseListResult,
    CourseRef,
    JobSpec,
    TaskRef,
    TaskSnapshot,
    now_iso,
)


class ArtifactDecisionTests(unittest.TestCase):
    def test_experiment_requiring_code_keeps_artifacts(self) -> None:
        task = TaskRef(
            "uplus",
            "t1",
            1,
            kind="experiment",
            title="实验一 Qt 项目",
            extra={"description": "需要提交源代码和工程文件"},
        )
        self.assertTrue(artifacts.decide_keep_artifacts(task))

    def test_experiment_explicit_code_flag(self) -> None:
        task = TaskRef("uplus", "t1", 1, kind="experiment", title="实验二", extra={"needs_code": True})
        self.assertTrue(artifacts.decide_keep_artifacts(task))
        task2 = TaskRef("uplus", "t1", 1, kind="experiment", title="实验二", extra={"needs_code": False})
        self.assertFalse(artifacts.decide_keep_artifacts(task2))

    def test_experiment_requiring_no_code_discards(self) -> None:
        task = TaskRef(
            "uplus",
            "t1",
            1,
            kind="experiment",
            title="实验报告",
            extra={"description": "无需提交代码, 只交实验报告"},
        )
        self.assertFalse(artifacts.decide_keep_artifacts(task))

    def test_ambiguous_experiment_asks_user(self) -> None:
        task = TaskRef(
            "uplus",
            "t1",
            1,
            kind="experiment",
            title="实验二",
            extra={"description": "完成实验并撰写报告"},
        )
        self.assertIsNone(artifacts.decide_keep_artifacts(task))

    def test_regular_homework_does_not_keep(self) -> None:
        task = TaskRef("uplus", "t1", 1, kind="homework", title="选择题作业")
        self.assertFalse(artifacts.decide_keep_artifacts(task))


class ArtifactStorageTests(unittest.TestCase):
    def test_sanitize_name(self) -> None:
        self.assertEqual(artifacts.sanitize_name(' Qt:项目/一? '), "Qt_项目_一_")
        self.assertEqual(artifacts.sanitize_name("CON"), "_CON")
        self.assertEqual(artifacts.sanitize_name(""), "未命名")

    def test_keeps_homework_dir_setting(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            home = Path(td) / "repo"
            with patch("camp.settings.load", return_value={"paths": {}}), patch("camp.settings.HOME", home):
                self.assertEqual(settings.homework_dir(), home.parent / "Homeworks")
            with patch("camp.settings.load", return_value={"paths": {"homework_dir": "../Custom"}}), patch("camp.settings.HOME", home):
                self.assertEqual(settings.homework_dir(), (home / "../Custom").resolve() if False else (home / "../Custom"))
            with patch("camp.settings.load", return_value={"paths": {"homework_dir": "D:/absolute"}}), patch("camp.settings.HOME", home):
                self.assertEqual(settings.homework_dir(), Path("D:/absolute"))

    def test_assignment_dir_by_subject_and_title(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            course = CourseRef("uplus", 1, "软件工程:实验", course_id="c1")
            task = TaskRef(
                "uplus",
                "abc12345",
                1,
                kind="experiment",
                title="Qt 计算器",
                extra={"description": "需要提交源代码"},
            )
            first = artifacts.resolve_assignment_dir(course, task, root=root)
            self.assertEqual(first, root / "软件工程_实验" / "Qt 计算器")
            self.assertTrue(first.is_dir())
            meta = json.loads((first / artifacts.META_NAME).read_text(encoding="utf-8"))
            self.assertEqual(meta["task_id"], "abc12345")
            self.assertEqual(meta["course_name"], "软件工程:实验")
            # 同一任务重跑复用目录
            self.assertEqual(artifacts.resolve_assignment_dir(course, task, root=root), first)

            other = TaskRef(
                "uplus",
                "def67890",
                2,
                kind="experiment",
                title="Qt 计算器",
                extra={"description": "需要提交源代码"},
            )
            second = artifacts.resolve_assignment_dir(course, other, root=root)
            self.assertEqual(second, root / "软件工程_实验" / "Qt 计算器_def67890")
            self.assertNotEqual(second, first)

    def test_apply_artifact_decision_sets_job_env(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            course = CourseRef("uplus", 1, "数据结构实验", course_id="c1")
            task = TaskRef("uplus", "t1", 1, kind="experiment", title="实验一")
            job = JobSpec("t1", 1, "experiment", "实验一", ["cmd"], {}, str(root / "run"))
            workspace = artifacts.apply_artifact_decision(job, course, task, True, root=root)
            self.assertEqual(workspace, root / "数据结构实验" / "实验一")
            self.assertTrue(workspace.is_dir())
            self.assertEqual(job.env["CAMP_KEEP_ARTIFACTS"], "1")
            self.assertEqual(job.env["CAMP_WORKSPACE_DIR"], str(workspace))
            self.assertEqual(job.to_dict()["workspace_dir"], str(workspace))

            job2 = JobSpec("t2", 2, "experiment", "实验二", ["cmd"], {}, str(root / "run"))
            self.assertIsNone(artifacts.apply_artifact_decision(job2, course, task, False, root=root))
            self.assertEqual(job2.env["CAMP_KEEP_ARTIFACTS"], "0")
            self.assertNotIn("CAMP_WORKSPACE_DIR", job2.env)


class _FakeAdapter:
    platform = "uplus"
    display_name = "U+"
    runnable_kinds = ("experiment", "homework")

    def __init__(self, root: Path, course: CourseRef, task: TaskRef) -> None:
        self.data_root = root / "data"
        self.course = course
        self.task = task

    def list_courses(self, ctx):
        return CourseListResult("uplus", "http://example.test", now_iso(), {}, [self.course])

    def select_courses(self, courses, selector):
        return courses

    def list_tasks(self, ctx, course):
        return TaskSnapshot("uplus", now_iso(), course, [self.task])

    def validate_task_scope(self, course, task):
        return True

    def run_dir(self, course):
        return self.data_root / str(course.course_id or course.key)

    def build_job(self, ctx, course, task, run_dir):
        return JobSpec(task.task_id, task.index, task.kind, task.title, ["cmd"], {}, str(run_dir))


class RunnerArtifactTests(unittest.TestCase):
    def test_run_creates_assignment_when_code_required(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            course = CourseRef("uplus", 1, "Qt 实验课", course_id="c1")
            task = TaskRef(
                "uplus",
                "t1",
                1,
                kind="experiment",
                title="Qt 计算器",
                actionable=True,
                entry_url="http://example.test/c1/t1",
                extra={"description": "需要提交源代码"},
            )
            adapter = _FakeAdapter(root, course, task)
            args = SimpleNamespace(
                adapter=adapter,
                state="",
                headed=False,
                course="1",
                only="",
                kind="",
                limit=0,
                use_cache=False,
                dry_run=False,
                fresh=False,
                keep_artifacts=False,
                discard_artifacts=False,
                concurrency=1,
                wait=True,
                command_name="camp task",
            )
            with patch("camp.task.artifacts.settings.homework_dir", return_value=root / "homework"), \
                    patch.object(scheduler, "dispatch_loop", return_value=0), \
                    redirect_stdout(io.StringIO()):
                rc = runner.cmd_run(args)
            self.assertEqual(rc, 0)
            workspace = root / "homework" / "Qt 实验课" / "Qt 计算器"
            self.assertTrue((workspace / artifacts.META_NAME).exists())
            manifest = json.loads((adapter.run_dir(course) / "dispatch_manifest.json").read_text(encoding="utf-8"))
            self.assertEqual(manifest["jobs"][0]["workspace_dir"], str(workspace))
            self.assertEqual(manifest["jobs"][0]["env"]["CAMP_KEEP_ARTIFACTS"], "1")

    def test_run_skips_assignment_for_normal_homework(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            course = CourseRef("uplus", 1, "数据结构", course_id="c2")
            task = TaskRef(
                "uplus",
                "t2",
                1,
                kind="homework",
                title="选择题作业",
                actionable=True,
                entry_url="http://example.test/c2/t2",
            )
            adapter = _FakeAdapter(root, course, task)
            args = SimpleNamespace(
                adapter=adapter,
                state="",
                headed=False,
                course="1",
                only="",
                kind="",
                limit=0,
                use_cache=False,
                dry_run=False,
                fresh=False,
                keep_artifacts=False,
                discard_artifacts=False,
                concurrency=1,
                wait=True,
                command_name="camp task",
            )
            with patch("camp.task.artifacts.settings.homework_dir", return_value=root / "homework"), \
                    patch.object(scheduler, "dispatch_loop", return_value=0), \
                    redirect_stdout(io.StringIO()):
                rc = runner.cmd_run(args)
            self.assertEqual(rc, 0)
            self.assertFalse((root / "homework" / "数据结构").exists())
            manifest = json.loads((adapter.run_dir(course) / "dispatch_manifest.json").read_text(encoding="utf-8"))
            self.assertNotIn("workspace_dir", manifest["jobs"][0])
            self.assertEqual(manifest["jobs"][0]["env"]["CAMP_KEEP_ARTIFACTS"], "0")


if __name__ == "__main__":
    unittest.main()
