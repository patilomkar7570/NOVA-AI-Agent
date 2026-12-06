"""
NOVA AI Agent — Advanced Intelligence, Orchestration, Resource Routing & Observability.

Modular extensions built on top of NOVA's existing `SharedMemory`, `Orchestrator`,
`TaskRouter`, and `registry` without duplicating working subsystems.
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import os
import re
import threading
import time
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable


# ---------------------------------------------------------------------------
# 1. Execution Observability & Diagnostics
# ---------------------------------------------------------------------------

_SENSITIVE_KEY_RE = re.compile(r"(password|token|secret|api_key|auth|cookie|credential)", re.IGNORECASE)


def _redact_sensitive(data: Any) -> Any:
    if isinstance(data, dict):
        return {
            k: ("[REDACTED]" if _SENSITIVE_KEY_RE.search(str(k)) else _redact_sensitive(v))
            for k, v in data.items()
        }
    if isinstance(data, list):
        return [_redact_sensitive(item) for item in data]
    return data


@dataclass
class TraceSpan:
    span_id: str
    name: str
    kind: str  # "step" | "tool" | "handoff" | "verification" | "model"
    started_at: float
    ended_at: float | None = None
    status: str = "running"
    retries: int = 0
    metadata: dict[str, Any] = field(default_factory=dict)

    @property
    def duration_ms(self) -> float:
        end = self.ended_at if self.ended_at is not None else time.perf_counter()
        return round(max(0.0, (end - self.started_at) * 1000.0), 2)


class ExecutionTracer:
    """Structured per-task execution trace and bottleneck diagnostics."""

    def __init__(self, task_id: str | None = None) -> None:
        self.task_id = task_id or f"trace-{uuid.uuid4().hex[:10]}"
        self.created_at = time.time()
        self._lock = threading.Lock()
        self._spans: list[TraceSpan] = []

    def start_span(self, name: str, kind: str = "step", metadata: dict[str, Any] | None = None) -> TraceSpan:
        span = TraceSpan(
            span_id=uuid.uuid4().hex[:8],
            name=name,
            kind=kind,
            started_at=time.perf_counter(),
            metadata=_redact_sensitive(metadata or {}),
        )
        with self._lock:
            self._spans.append(span)
        return span

    def finish_span(
        self,
        span: TraceSpan,
        *,
        status: str = "ok",
        retries: int = 0,
        error: str | None = None,
    ) -> None:
        span.ended_at = time.perf_counter()
        span.status = status
        span.retries = retries
        if error:
            span.metadata["error"] = str(error)[:300]

    def summary(self) -> dict[str, Any]:
        with self._lock:
            spans = list(self._spans)
        total_ms = round(sum(s.duration_ms for s in spans), 2)
        failures = [s for s in spans if s.status != "ok"]
        slowest = max(spans, key=lambda s: s.duration_ms, default=None)
        return {
            "task_id": self.task_id,
            "span_count": len(spans),
            "total_duration_ms": total_ms,
            "failure_count": len(failures),
            "total_retries": sum(s.retries for s in spans),
            "bottleneck": (
                {"name": slowest.name, "kind": slowest.kind, "duration_ms": slowest.duration_ms}
                if slowest
                else None
            ),
            "spans": [
                {
                    "span_id": s.span_id,
                    "name": s.name,
                    "kind": s.kind,
                    "status": s.status,
                    "duration_ms": s.duration_ms,
                    "retries": s.retries,
                    "metadata": s.metadata,
                }
                for s in spans
            ],
        }


# ---------------------------------------------------------------------------
# 2. Advanced Self-Evaluation & Verification
# ---------------------------------------------------------------------------

@dataclass
class VerificationReport:
    passed: bool
    issues: list[str] = field(default_factory=list)
    attempts: int = 1
    corrected: bool = False


class VerificationLoop:
    """Bounded post-execution verification with targeted auto-correction."""

    def __init__(self, max_attempts: int = 2) -> None:
        self.max_attempts = max(1, int(max_attempts))

    def verify(
        self,
        objective: str,
        output: Any,
        *,
        checks: list[Callable[[Any], tuple[bool, str]]] | None = None,
        corrector: Callable[[Any, list[str]], Any] | None = None,
        tracer: ExecutionTracer | None = None,
    ) -> tuple[Any, VerificationReport]:
        current = output
        attempts = 0
        corrected = False

        while attempts < self.max_attempts:
            attempts += 1
            span = tracer.start_span(f"verify_attempt_{attempts}", kind="verification") if tracer else None
            issues: list[str] = []

            if current is None or (isinstance(current, str) and not current.strip()):
                issues.append("Output is empty.")
            elif isinstance(current, dict) and current.get("status") in {"failed", "error"}:
                issues.append(f"Result status is {current.get('status')}: {current.get('error', 'unknown')}")

            for check_fn in checks or []:
                try:
                    ok, msg = check_fn(current)
                    if not ok:
                        issues.append(msg or "Custom verification check failed.")
                except Exception as exc:
                    issues.append(f"Verification check raised {type(exc).__name__}: {exc}")

            if not issues:
                if span and tracer:
                    tracer.finish_span(span, status="ok", retries=attempts - 1)
                return current, VerificationReport(
                    passed=True,
                    issues=[],
                    attempts=attempts,
                    corrected=corrected,
                )

            if span and tracer:
                tracer.finish_span(span, status="failed", retries=attempts - 1, error="; ".join(issues))

            if corrector is None or attempts >= self.max_attempts:
                return current, VerificationReport(
                    passed=False,
                    issues=issues,
                    attempts=attempts,
                    corrected=corrected,
                )

            current = corrector(current, issues)
            corrected = True

        return current, VerificationReport(passed=False, issues=["Max verification attempts reached."], attempts=attempts, corrected=corrected)


# ---------------------------------------------------------------------------
# 3. Persistent Long-Horizon Checkpointing & Resume
# ---------------------------------------------------------------------------

class CheckpointManager:
    """Persists step-level checkpoints in SharedMemory for interruption recovery."""

    def __init__(self, memory: Any) -> None:
        self.memory = memory

    def save_checkpoint(
        self,
        task_id: str,
        step_id: str,
        status: str,
        output: Any = None,
        decisions: dict[str, Any] | None = None,
    ) -> None:
        import json

        key = f"checkpoint:{task_id}"
        existing = self.load_checkpoint(task_id)
        steps = existing.get("steps", {})
        steps[step_id] = {
            "status": status,
            "output": output,
            "updated_at": time.time(),
        }
        merged_decisions = {**(existing.get("decisions", {})), **(decisions or {})}
        self.memory.set_preference(
            key,
            json.dumps({
                "task_id": task_id,
                "steps": steps,
                "decisions": merged_decisions,
                "updated_at": time.time(),
            }),
        )

    def load_checkpoint(self, task_id: str) -> dict[str, Any]:
        import json

        raw = self.memory.get_preference(f"checkpoint:{task_id}")
        if isinstance(raw, dict):
            return raw
        if isinstance(raw, str) and raw.strip():
            try:
                parsed = json.loads(raw)
                return parsed if isinstance(parsed, dict) else {}
            except Exception:
                return {}
        return {}

    def pending_steps(self, task_id: str, all_step_ids: list[str]) -> list[str]:
        cp = self.load_checkpoint(task_id)
        done = {
            sid
            for sid, info in (cp.get("steps") or {}).items()
            if isinstance(info, dict) and info.get("status") == "completed"
        }
        return [sid for sid in all_step_ids if sid not in done]


# ---------------------------------------------------------------------------
# 4. Intelligent Parallel Agent Orchestration
# ---------------------------------------------------------------------------

@dataclass
class SubtaskSpec:
    step_id: str
    fn: Callable[[dict[str, Any]], Any]
    depends_on: list[str] = field(default_factory=list)
    resource_key: str | None = None
    timeout_seconds: float = 30.0


class ParallelStepExecutor:
    """DAG-aware concurrent executor with resource locks, timeouts, and failure isolation."""

    def __init__(self, max_concurrency: int = 4) -> None:
        self.max_concurrency = max(1, int(max_concurrency))
        self._resource_locks: dict[str, threading.Lock] = {}
        self._locks_guard = threading.Lock()

    def _lock_for(self, key: str | None) -> threading.Lock | None:
        if not key:
            return None
        with self._locks_guard:
            if key not in self._resource_locks:
                self._resource_locks[key] = threading.Lock()
            return self._resource_locks[key]

    def execute_dag(
        self,
        subtasks: list[SubtaskSpec],
        *,
        tracer: ExecutionTracer | None = None,
    ) -> dict[str, dict[str, Any]]:
        remaining = {t.step_id: t for t in subtasks}
        results: dict[str, dict[str, Any]] = {}

        def _run_one(spec: SubtaskSpec, dep_outputs: dict[str, Any]) -> Any:
            span = tracer.start_span(spec.step_id, kind="step") if tracer else None
            lock = self._lock_for(spec.resource_key)
            try:
                if lock is not None:
                    with lock:
                        out = spec.fn(dep_outputs)
                else:
                    out = spec.fn(dep_outputs)
                if span and tracer:
                    tracer.finish_span(span, status="ok")
                return out
            except Exception as exc:
                if span and tracer:
                    tracer.finish_span(span, status="failed", error=str(exc))
                raise

        with concurrent.futures.ThreadPoolExecutor(max_workers=self.max_concurrency) as pool:
            while remaining:
                ready = [
                    spec
                    for spec in remaining.values()
                    if all(dep in results for dep in spec.depends_on)
                ]
                if not ready:
                    # Unresolvable dependency (cycle or missing dep)
                    for sid in list(remaining.keys()):
                        results[sid] = {"status": "failed", "error": "Unresolvable dependency"}
                        remaining.pop(sid, None)
                    break

                futures: dict[concurrent.futures.Future, SubtaskSpec] = {}
                for spec in ready:
                    dep_failed = [d for d in spec.depends_on if results[d].get("status") != "ok"]
                    if dep_failed:
                        results[spec.step_id] = {
                            "status": "skipped",
                            "error": f"Upstream dependency failed: {dep_failed}",
                        }
                        remaining.pop(spec.step_id, None)
                        continue
                    dep_outputs = {d: results[d].get("output") for d in spec.depends_on}
                    futures[pool.submit(_run_one, spec, dep_outputs)] = spec

                for fut, spec in futures.items():
                    remaining.pop(spec.step_id, None)
                    try:
                        out = fut.result(timeout=spec.timeout_seconds)
                        results[spec.step_id] = {"status": "ok", "output": out}
                    except concurrent.futures.TimeoutError:
                        results[spec.step_id] = {"status": "failed", "error": f"Timed out after {spec.timeout_seconds}s"}
                    except Exception as exc:
                        results[spec.step_id] = {"status": "failed", "error": f"{type(exc).__name__}: {exc}"}

        return results


# ---------------------------------------------------------------------------
# 5. Dynamic Skills & Tool Discovery
# ---------------------------------------------------------------------------

@dataclass
class SkillManifest:
    name: str
    description: str
    input_schema: dict[str, type]
    handler: Callable[..., Any]
    permission_level: str = "safe"  # "safe" | "confirm" | "restricted"
    required_args: list[str] = field(default_factory=list)


class DynamicSkillRegistry:
    """Modular local skill registry with schema validation and permission enforcement."""

    def __init__(self) -> None:
        self._skills: dict[str, SkillManifest] = {}

    def register(self, manifest: SkillManifest) -> None:
        self._skills[manifest.name] = manifest

    def list_skills(self) -> list[dict[str, Any]]:
        return [
            {
                "name": s.name,
                "description": s.description,
                "permission_level": s.permission_level,
                "required_args": list(s.required_args),
            }
            for s in self._skills.values()
        ]

    def invoke(
        self,
        name: str,
        args: dict[str, Any] | None = None,
        *,
        approval_callback: Callable[[SkillManifest, dict[str, Any]], bool] | None = None,
    ) -> Any:
        if name not in self._skills:
            raise KeyError(f"Unknown skill: {name}")
        manifest = self._skills[name]
        payload = args or {}

        for req in manifest.required_args:
            if req not in payload:
                raise ValueError(f"Missing required argument '{req}' for skill '{name}'")

        for key, expected_type in manifest.input_schema.items():
            if key in payload and not isinstance(payload[key], expected_type):
                raise TypeError(
                    f"Argument '{key}' for skill '{name}' expected {expected_type.__name__}, got {type(payload[key]).__name__}"
                )

        if manifest.permission_level == "restricted":
            if approval_callback is None or not approval_callback(manifest, payload):
                raise PermissionError(f"Skill '{name}' requires explicit approval.")
        elif manifest.permission_level == "confirm" and approval_callback is not None:
            if not approval_callback(manifest, payload):
                raise PermissionError(f"Skill '{name}' was denied by approval policy.")

        return manifest.handler(**payload)


# ---------------------------------------------------------------------------
# 6. Intelligent Context & Memory Management
# ---------------------------------------------------------------------------

class ContextBudgetManager:
    """Token-budgeted context assembler with deduplication and pinned constraints."""

    def __init__(self, max_tokens: int = 4000) -> None:
        self.max_tokens = max(256, int(max_tokens))

    @staticmethod
    def estimate_tokens(text: str) -> int:
        return max(1, len(text) // 4)

    def build_context(
        self,
        *,
        pinned_constraints: list[str] | None = None,
        memories: list[str] | None = None,
        tool_outputs: list[str] | None = None,
    ) -> dict[str, Any]:
        budget = self.max_tokens
        selected_constraints: list[str] = []
        selected_memories: list[str] = []
        selected_outputs: list[str] = []
        seen_hashes: set[str] = set()

        def _try_add(items: list[str] | None, target: list[str]) -> None:
            nonlocal budget
            for item in items or []:
                text = str(item).strip()
                if not text:
                    continue
                digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
                if digest in seen_hashes:
                    continue
                cost = self.estimate_tokens(text)
                if cost <= budget:
                    seen_hashes.add(digest)
                    target.append(text)
                    budget -= cost

        _try_add(pinned_constraints, selected_constraints)
        _try_add(memories, selected_memories)
        _try_add(tool_outputs, selected_outputs)

        return {
            "pinned_constraints": selected_constraints,
            "memories": selected_memories,
            "tool_outputs": selected_outputs,
            "remaining_tokens": budget,
            "used_tokens": self.max_tokens - budget,
        }


# ---------------------------------------------------------------------------
# 7. Resource-Aware Local Model Routing
# ---------------------------------------------------------------------------

@dataclass
class LocalModelSpec:
    name: str
    capabilities: set[str]  # e.g. {"reasoning", "coding", "vision", "chat"}
    ram_mb: int
    context_window: int
    priority: int = 1


class ResourceAwareModelRouter:
    """Selects local models by capability, available RAM, and avoids simultaneous heavy loads."""

    def __init__(
        self,
        models: list[LocalModelSpec] | None = None,
        *,
        available_ram_mb: int | None = None,
    ) -> None:
        self.models = models or [
            LocalModelSpec("qwen2.5:1.5b", {"chat", "reasoning"}, ram_mb=1400, context_window=8192, priority=1),
            LocalModelSpec("qwen2.5-coder:7b", {"coding", "reasoning"}, ram_mb=5200, context_window=16384, priority=2),
            LocalModelSpec("llava:7b", {"vision", "chat"}, ram_mb=5500, context_window=4096, priority=2),
        ]
        self._available_ram_mb = available_ram_mb
        self._loaded_model: str | None = None

    def available_ram_mb(self) -> int:
        if self._available_ram_mb is not None:
            return self._available_ram_mb
        try:
            import psutil  # type: ignore
            return int(psutil.virtual_memory().available // (1024 * 1024))
        except Exception:
            return 8192

    def select_model(self, capability: str, *, required_context: int = 2048) -> LocalModelSpec:
        ram = self.available_ram_mb()
        candidates = [
            m
            for m in self.models
            if capability in m.capabilities and m.ram_mb <= ram and m.context_window >= required_context
        ]
        if not candidates:
            # Graceful fallback to smallest available model
            candidates = sorted(self.models, key=lambda m: m.ram_mb)
        else:
            candidates.sort(key=lambda m: (-m.priority, m.ram_mb))
        chosen = candidates[0]
        self._loaded_model = chosen.name
        return chosen

    @property
    def loaded_model(self) -> str | None:
        return self._loaded_model
