import tempfile
import threading
import time
import unittest
from pathlib import Path

from nova_agents.intelligence import (
    CheckpointManager,
    ContextBudgetManager,
    DynamicSkillRegistry,
    ExecutionTracer,
    LocalModelSpec,
    ParallelStepExecutor,
    ResourceAwareModelRouter,
    SkillManifest,
    SubtaskSpec,
    VerificationLoop,
)
from nova_agents.memory import SharedMemory


class IntelligenceUpgradeTests(unittest.TestCase):
    def test_verification_loop_auto_corrects_within_budget(self):
        tracer = ExecutionTracer("task-verify")
        loop = VerificationLoop(max_attempts=3)

        def check_non_empty_list(val):
            return (isinstance(val, list) and len(val) > 0, "Expected non-empty list")

        def corrector(val, issues):
            return ["fixed-item"]

        out, report = loop.verify(
            "Produce items",
            [],
            checks=[check_non_empty_list],
            corrector=corrector,
            tracer=tracer,
        )
        self.assertTrue(report.passed)
        self.assertTrue(report.corrected)
        self.assertEqual(report.attempts, 2)
        self.assertEqual(out, ["fixed-item"])
        self.assertEqual(tracer.summary()["span_count"], 2)

    def test_checkpoint_manager_resumes_only_pending_steps(self):
        with tempfile.TemporaryDirectory() as tmp:
            mem = SharedMemory(Path(tmp) / "mem.sqlite3")
            cp = CheckpointManager(mem)
            cp.save_checkpoint("task-1", "step-1", "completed", output={"ok": True}, decisions={"browser": "chrome"})
            cp.save_checkpoint("task-1", "step-2", "failed", output=None)

            pending = cp.pending_steps("task-1", ["step-1", "step-2", "step-3"])
            self.assertEqual(pending, ["step-2", "step-3"])
            loaded = cp.load_checkpoint("task-1")
            self.assertEqual(loaded["decisions"]["browser"], "chrome")

    def test_parallel_dag_execution_and_benchmark_speedup(self):
        tracer = ExecutionTracer("task-dag")
        executor = ParallelStepExecutor(max_concurrency=3)
        shared_log = []

        def make_worker(label: str, delay: float):
            def _fn(deps):
                time.sleep(delay)
                shared_log.append(label)
                return f"{label}-done"
            return _fn

        subtasks = [
            SubtaskSpec("a", make_worker("a", 0.08), resource_key="file1"),
            SubtaskSpec("b", make_worker("b", 0.08), resource_key="file2"),
            SubtaskSpec("c", make_worker("c", 0.08), resource_key="file3"),
            SubtaskSpec("agg", lambda deps: f"{deps['a']}+{deps['b']}+{deps['c']}", depends_on=["a", "b", "c"]),
        ]
        t0 = time.perf_counter()
        results = executor.execute_dag(subtasks, tracer=tracer)
        elapsed = time.perf_counter() - t0

        self.assertEqual(results["agg"]["status"], "ok")
        self.assertEqual(results["agg"]["output"], "a-done+b-done+c-done")
        # 3x 0.08s concurrent should finish well under sequential 0.24s
        self.assertLess(elapsed, 0.20)
        summary = tracer.summary()
        self.assertEqual(summary["failure_count"], 0)
        self.assertIsNotNone(summary["bottleneck"])

    def test_parallel_failure_isolation(self):
        executor = ParallelStepExecutor(max_concurrency=2)
        subtasks = [
            SubtaskSpec("ok_step", lambda _: "ok"),
            SubtaskSpec("bad_step", lambda _: (_ for _ in ()).throw(RuntimeError("boom"))),
            SubtaskSpec("downstream", lambda _: "never", depends_on=["bad_step"]),
        ]
        results = executor.execute_dag(subtasks)
        self.assertEqual(results["ok_step"]["status"], "ok")
        self.assertEqual(results["bad_step"]["status"], "failed")
        self.assertEqual(results["downstream"]["status"], "skipped")

    def test_dynamic_skill_registry_validation_and_permissions(self):
        reg = DynamicSkillRegistry()
        reg.register(
            SkillManifest(
                name="sum_numbers",
                description="Add two integers",
                input_schema={"a": int, "b": int},
                required_args=["a", "b"],
                handler=lambda a, b: a + b,
                permission_level="safe",
            )
        )
        reg.register(
            SkillManifest(
                name="delete_file",
                description="Delete a file",
                input_schema={"path": str},
                required_args=["path"],
                handler=lambda path: f"deleted:{path}",
                permission_level="restricted",
            )
        )
        self.assertEqual(reg.invoke("sum_numbers", {"a": 2, "b": 3}), 5)
        with self.assertRaises(TypeError):
            reg.invoke("sum_numbers", {"a": "2", "b": 3})
        with self.assertRaises(PermissionError):
            reg.invoke("delete_file", {"path": "x.txt"})
        self.assertEqual(
            reg.invoke("delete_file", {"path": "x.txt"}, approval_callback=lambda m, p: True),
            "deleted:x.txt",
        )

    def test_context_budget_manager_deduplicates_and_preserves_constraints(self):
        mgr = ContextBudgetManager(max_tokens=100)
        ctx = mgr.build_context(
            pinned_constraints=["Never leak secrets"],
            memories=["User prefers concise answers"],
            tool_outputs=["duplicate output", "duplicate output", "x" * 1000],
        )
        self.assertEqual(ctx["pinned_constraints"], ["Never leak secrets"])
        self.assertEqual(ctx["tool_outputs"], ["duplicate output"])
        self.assertGreaterEqual(ctx["remaining_tokens"], 0)

    def test_resource_aware_model_router_respects_ram_and_capabilities(self):
        models = [
            LocalModelSpec("tiny-chat", {"chat", "reasoning"}, ram_mb=1000, context_window=4096, priority=1),
            LocalModelSpec("big-coder", {"coding", "reasoning"}, ram_mb=6000, context_window=16384, priority=3),
        ]
        low_ram_router = ResourceAwareModelRouter(models, available_ram_mb=2048)
        self.assertEqual(low_ram_router.select_model("coding").name, "tiny-chat")

        high_ram_router = ResourceAwareModelRouter(models, available_ram_mb=8192)
        self.assertEqual(high_ram_router.select_model("coding").name, "big-coder")

    def test_tracer_redacts_sensitive_metadata(self):
        tracer = ExecutionTracer("task-sec")
        span = tracer.start_span("auth_step", metadata={"api_key": "sk-secret", "url": "https://nova.test"})
        tracer.finish_span(span, status="ok")
        meta = tracer.summary()["spans"][0]["metadata"]
        self.assertEqual(meta["api_key"], "[REDACTED]")
        self.assertEqual(meta["url"], "https://nova.test")


if __name__ == "__main__":
    unittest.main()
