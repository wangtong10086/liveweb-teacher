#!/usr/bin/env python3
"""Generate a teacher trajectory dataset with runtime pools and non-blocking queues."""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from collections import Counter, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from teacher.bridge import TaskRegistryBridge
from teacher.bridge._imports import ensure_arena_on_path
from teacher.core import TeacherConfig
from teacher.core.types import PlannedTaskJob, RuntimeLease, RuntimePoolStats, SolveContext, TaskJob
from teacher.dataset_generation import (
    BalancedTaskStream,
    URLWarmRegistry,
    enumerate_trainable_combos,
    is_cache_hit_replay_compatible,
    pick_dispatchable_network_index,
    route_mode_for_urls,
)
from teacher.exporter import export_sft_jsonl, export_trajectory_jsonl
from teacher.exporter.sft_jsonl import is_online_export_allowed, load_online_trainable_templates
from teacher.planner import DomainAwareCompositePlanner
from teacher.runtime import CacheReplayExecutor, LiveWebArenaAdapter, compare_cache_hit_results
from teacher.solvers import build_default_registry
from teacher.telemetry import summarize_result


NETWORK_PLUGIN_LIMITS = {
    "stooq": 1,
    "taostats": 1,
    "coingecko": 2,
    "hackernews": 2,
    "hybrid": 2,
}


def _default_output_root() -> Path:
    return Path("/data/liveweb_teacher_runs") / f"teacher_dataset_{time.strftime('%Y%m%d_%H%M%S')}"


def _json_dump(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _combo_key(templates: list[str] | tuple[str, ...]) -> str:
    return ",".join(templates)


def _failure_reason(meta: dict[str, Any]) -> str:
    return (
        str(meta.get("failure_reason") or "").strip()
        or str(meta.get("validation_failure_reason") or "").strip()
        or ("score_below_1.0" if not meta.get("success") and meta.get("score") not in (None, 1.0) else "")
        or "unknown"
    )


def _default_cache_dir(config: TeacherConfig) -> Path:
    return Path(
        os.environ.get("LIVEWEB_CACHE_DIR")
        or (config.arena_path / ".cache" / "liveweb")
    )


def _required_plugins(task_spec, composite_plan) -> list[str]:
    plugins: set[str] = {str(subtask.plugin_name) for subtask in task_spec.subtasks if str(subtask.plugin_name) in NETWORK_PLUGIN_LIMITS}
    for planned in composite_plan.actions:
        if planned.action.action_type != "goto":
            continue
        url = str(planned.action.params.get("url", "")).lower()
        if "stooq.com" in url:
            plugins.add("stooq")
        elif "coingecko.com" in url:
            plugins.add("coingecko")
        elif "news.ycombinator.com" in url:
            plugins.add("hackernews")
        elif "taostats.io" in url:
            plugins.add("taostats")
    return sorted(plugins)


def _planned_urls(composite_plan) -> list[str]:
    urls: list[str] = []
    for planned in composite_plan.actions:
        if planned.action.action_type != "goto":
            continue
        url = str(planned.action.params.get("url", "")).strip()
        if url:
            urls.append(url)
    return urls


@dataclass
class PlannerContext:
    config: TeacherConfig
    bridge: TaskRegistryBridge
    registry: Any
    planner: DomainAwareCompositePlanner
    cache_manager: Any

    @classmethod
    def build(cls) -> "PlannerContext":
        config = TeacherConfig()
        ensure_arena_on_path(config)
        from liveweb_arena.core.cache import CacheManager

        return cls(
            config=config,
            bridge=TaskRegistryBridge(config),
            registry=build_default_registry(),
            planner=DomainAwareCompositePlanner(),
            cache_manager=CacheManager(_default_cache_dir(config)),
        )

    async def plan_job(self, job: TaskJob) -> PlannedTaskJob:
        task_spec = await self.bridge.build_task_spec(job.task_id)
        subplans = []
        for subtask in task_spec.subtasks:
            solver = self.registry.get_solver(subtask)
            subplans.append(await solver.plan(SolveContext(task_spec=task_spec, subtask=subtask)))
        composite = await self.planner.build_plan(task_spec, subplans)
        planned_urls = _planned_urls(composite)
        predicted_mode, cold_urls = route_mode_for_urls(planned_urls, self.cache_manager.get_cached)
        return PlannedTaskJob(
            job=job,
            task_spec=task_spec,
            plan=composite,
            planned_urls=planned_urls,
            required_plugins=_required_plugins(task_spec, composite),
            predicted_mode=predicted_mode,
            cold_urls=cold_urls,
        )


@dataclass
class AdapterSlot:
    lease: RuntimeLease
    config: TeacherConfig
    adapter: LiveWebArenaAdapter | None = None

    async def get_adapter(self) -> LiveWebArenaAdapter:
        if self.adapter is None:
            self.adapter = LiveWebArenaAdapter(self.config)
        return self.adapter

    async def restart(self) -> None:
        if self.adapter is not None:
            try:
                await self.adapter.close()
            except Exception:
                pass
        self.adapter = LiveWebArenaAdapter(self.config)
        self.lease.restart_count += 1

    async def shutdown(self) -> None:
        if self.adapter is not None:
            await self.adapter.close()
            self.adapter = None


@dataclass
class ReplaySlot:
    lease: RuntimeLease
    config: TeacherConfig
    cache_manager: Any
    executor: CacheReplayExecutor | None = None

    async def get_executor(self) -> CacheReplayExecutor:
        if self.executor is None:
            self.executor = CacheReplayExecutor(self.config, cache_manager=self.cache_manager)
        return self.executor

    async def restart(self) -> None:
        self.executor = CacheReplayExecutor(self.config, cache_manager=self.cache_manager)
        self.lease.restart_count += 1

    async def shutdown(self) -> None:
        self.executor = None


def _runtime_pool_stats(pool_name: str, capacity: int, running: int, queued: int) -> RuntimePoolStats:
    return RuntimePoolStats(pool_name=pool_name, capacity=capacity, running=running, queued=queued)


def _bucket_from_task_id(task_id: int) -> str:
    variation_seed = (task_id - 1) % 10000
    num_subtasks = (variation_seed % 4) + 1
    return {
        1: "num_task1",
        2: "num_task2",
        3: "num_task3",
    }[num_subtasks]


def _load_existing_success_state(trajectory_path: Path) -> tuple[set[tuple[int, int]], Counter, Counter]:
    if not trajectory_path.exists():
        return set(), Counter(), Counter()
    latest_rows: dict[tuple[int, int], dict[str, Any]] = {}
    order: list[tuple[int, int]] = []
    for line in trajectory_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        key = (int(row["task_id"]), int(row["seed"]))
        if key not in latest_rows:
            order.append(key)
        latest_rows[key] = row
    success_by_bucket: Counter = Counter()
    success_by_template_combo: Counter = Counter()
    for key in order:
        row = latest_rows[key]
        success_by_bucket[_bucket_from_task_id(int(row["task_id"]))] += 1
        templates = row.get("templates") or []
        combo_templates = [template_name for _, template_name in templates]
        success_by_template_combo[_combo_key(combo_templates)] += 1
    return set(latest_rows.keys()), success_by_bucket, success_by_template_combo


def _progress_payload(
    counters: dict[str, Any],
    *,
    cache_queue_size: int,
    network_queue_size: int,
    running_cache: int,
    running_network: int,
    cache_capacity: int,
    network_capacity: int,
    warm_registry: URLWarmRegistry,
) -> dict[str, Any]:
    return {
        "success_by_bucket": dict(counters["success_by_bucket"]),
        "success_by_template_combo": dict(counters["success_by_template_combo"]),
        "attempts_by_bucket": dict(counters["attempts_by_bucket"]),
        "success_by_cache_mode": dict(counters["success_by_cache_mode"]),
        "attempts_by_cache_mode": dict(counters["attempts_by_cache_mode"]),
        "failure_taxonomy": dict(counters["failure_taxonomy"]),
        "queue_size_by_mode": {
            "cache_hit": cache_queue_size,
            "network_bound": network_queue_size,
        },
        "running_by_mode": {
            "cache_hit": running_cache,
            "network_bound": running_network,
        },
        "runtime_pool_utilization": {
            "cache_hit": _runtime_pool_stats("cache_hit", cache_capacity, running_cache, cache_queue_size).to_dict(),
            "network_bound": _runtime_pool_stats("network_bound", network_capacity, running_network, network_queue_size).to_dict(),
        },
        "misclassified_cache_hit_count": counters["misclassified_cache_hit_count"],
        "url_warm_registry_stats": warm_registry.stats().to_dict(),
        "runtime_restarts": counters["runtime_restarts"],
        "per_plugin_network_running": dict(counters["running_by_plugin"]),
        "cache_hit_consistency": {
            "checked": counters["consistency_checked"],
            "passed": counters["consistency_passed"],
            "failed": counters["consistency_failed"],
            "diff_taxonomy": dict(counters["consistency_diff_taxonomy"]),
        },
        "completed_attempts": counters["completed_attempts"],
        "failures": counters["failures"],
    }


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output-root", default=str(_default_output_root()))
    parser.add_argument("--num-task1", type=int, default=2000)
    parser.add_argument("--num-task2", type=int, default=1500)
    parser.add_argument("--num-task3", type=int, default=500)
    parser.add_argument(
        "--bucket-schedule",
        default="num_task1,num_task2,num_task3",
        help="Comma-separated weighted bucket rotation order, e.g. 'num_task2,num_task3,num_task2,num_task3,num_task1'.",
    )
    parser.add_argument("--coverage", default="/home/xmyf/liveweb-teacher/docs/online_teacher_coverage.json")
    parser.add_argument("--max-failures", type=int, default=10000)
    parser.add_argument("--cache-hit-runtimes", type=int, default=50)
    parser.add_argument(
        "--cache-hit-execution-mode",
        default=TeacherConfig().cache_hit_execution_mode,
        choices=("legacy_runtime", "shadow_compare", "replay_only"),
    )
    args = parser.parse_args()

    output_root = Path(args.output_root)
    output_root.mkdir(parents=True, exist_ok=True)
    trajectory_path = output_root / "teacher_trajectories.jsonl"
    sft_path = output_root / "teacher_sft.jsonl"
    failure_path = output_root / "teacher_failures.jsonl"
    manifest_path = output_root / "manifest.json"
    progress_path = output_root / "progress.json"
    summary_path = output_root / "summary.json"
    consistency_report_path = output_root / "cache_hit_consistency_report.json"

    planner_ctx = PlannerContext.build()
    compatible_templates = set(planner_ctx.config.cache_hit_compatible_templates)
    allowed_replay_actions = set(planner_ctx.config.cache_hit_replay_allowed_actions)
    trainable_templates = load_online_trainable_templates(args.coverage)
    existing_success_keys, existing_success_by_bucket, existing_success_by_template_combo = _load_existing_success_state(trajectory_path)
    target_counts = {"num_task1": args.num_task1, "num_task2": args.num_task2, "num_task3": args.num_task3}
    bucket_sizes = {"num_task1": 1, "num_task2": 2, "num_task3": 3}
    requested_bucket_schedule = [item.strip() for item in str(args.bucket_schedule).split(",") if item.strip()]
    valid_buckets = set(bucket_sizes)
    invalid_buckets = [bucket for bucket in requested_bucket_schedule if bucket not in valid_buckets]
    if invalid_buckets:
        raise ValueError(f"Invalid bucket names in --bucket-schedule: {invalid_buckets}")
    if not requested_bucket_schedule:
        requested_bucket_schedule = ["num_task1", "num_task2", "num_task3"]
    bucket_cycle = deque(requested_bucket_schedule)

    streams: dict[str, BalancedTaskStream] = {}
    combo_pool_summary: dict[str, Any] = {}
    for bucket, num_subtasks in bucket_sizes.items():
        combos = enumerate_trainable_combos(trainable_templates, num_subtasks, exact_combo_size=True)
        streams[bucket] = BalancedTaskStream(combos, num_subtasks)
        combo_pool_summary[bucket] = {
            "target": target_counts[bucket],
            "eligible_combo_count": len(combos),
            "sample_combo_templates": [list(item.template_names) for item in combos[:10]],
        }

    network_capacity = sum(NETWORK_PLUGIN_LIMITS.values())
    _json_dump(
        manifest_path,
        {
            "goal": target_counts,
            "coverage": str(args.coverage),
            "trainable_templates": sorted(trainable_templates),
            "combo_pool_summary": combo_pool_summary,
            "bucket_schedule": requested_bucket_schedule,
            "prompt_serialization_mode": "arena_protocol",
            "strict_score_requirement": 1.0,
            "cache_hit_execution_mode": args.cache_hit_execution_mode,
            "cache_hit_compatible_templates": sorted(compatible_templates),
            "cache_hit_replay_allowed_actions": sorted(allowed_replay_actions),
            "cache_hit_runtime_capacity": args.cache_hit_runtimes,
            "network_runtime_capacity": network_capacity,
            "network_plugin_limits": NETWORK_PLUGIN_LIMITS,
            "output_files": {
                "trajectory_jsonl": str(trajectory_path),
                "sft_jsonl": str(sft_path),
                "failure_jsonl": str(failure_path),
                "progress_json": str(progress_path),
                "summary_json": str(summary_path),
                "consistency_report_json": str(consistency_report_path),
            },
        },
    )

    cache_pool: deque[Any] = deque()
    if args.cache_hit_execution_mode == "legacy_runtime":
        cache_pool.extend(
            AdapterSlot(
                lease=RuntimeLease(lease_id=f"cache-{idx}", mode="cache_hit"),
                config=planner_ctx.config,
            )
            for idx in range(args.cache_hit_runtimes)
        )
    else:
        cache_pool.extend(
            ReplaySlot(
                lease=RuntimeLease(lease_id=f"cache-{idx}", mode="cache_hit"),
                config=planner_ctx.config,
                cache_manager=planner_ctx.cache_manager,
            )
            for idx in range(args.cache_hit_runtimes)
        )
    network_pool: deque[AdapterSlot] = deque(
        AdapterSlot(
            lease=RuntimeLease(lease_id=f"network-{idx}", mode="network_bound"),
            config=planner_ctx.config,
        )
        for idx in range(network_capacity)
    )

    cache_ready: deque[PlannedTaskJob] = deque()
    network_ready: deque[PlannedTaskJob] = deque()
    warm_registry = URLWarmRegistry()
    active_tasks: set[asyncio.Task] = set()

    counters = {
        "success_by_bucket": Counter(existing_success_by_bucket),
        "success_by_template_combo": Counter(existing_success_by_template_combo),
        "attempts_by_bucket": Counter(),
        "success_by_cache_mode": Counter(),
        "attempts_by_cache_mode": Counter(),
        "failure_taxonomy": Counter(),
        "running_by_plugin": Counter(),
        "misclassified_cache_hit_count": 0,
        "runtime_restarts": 0,
        "consistency_checked": 0,
        "consistency_passed": 0,
        "consistency_failed": 0,
        "consistency_diff_taxonomy": Counter(),
        "completed_attempts": 0,
        "failures": 0,
    }
    success_payloads: list[dict[str, Any]] = []
    consistency_rows: list[dict[str, Any]] = []
    scheduled_keys: set[tuple[int, int]] = set()

    def bucket_done(bucket: str) -> bool:
        return counters["success_by_bucket"][bucket] >= target_counts[bucket]

    def next_bucket() -> str | None:
        for _ in range(len(bucket_cycle)):
            bucket = bucket_cycle[0]
            bucket_cycle.rotate(-1)
            if not bucket_done(bucket):
                return bucket
        return None

    async def build_task_job(bucket: str) -> PlannedTaskJob:
        while True:
            task_id, combo = streams[bucket].next()
            key = (int(task_id), int((task_id - 1) % 10000))
            if key in existing_success_keys or key in scheduled_keys:
                continue
            counters["attempts_by_bucket"][bucket] += 1
            job = TaskJob(
                job_id=uuid4().hex,
                task_id=task_id,
                bucket=bucket,
                combo_templates=list(combo.template_names),
            )
            scheduled_keys.add(key)
            return await planner_ctx.plan_job(job)

    def enqueue_planned_job(planned_job: PlannedTaskJob) -> None:
        if planned_job.predicted_mode == "cache_hit":
            cache_ready.append(planned_job)
            return
        claimed_urls, waiting_urls = warm_registry.register(planned_job)
        planned_job.claimed_urls = claimed_urls
        planned_job.waiting_urls = waiting_urls
        if waiting_urls:
            return
        network_ready.append(planned_job)

    async def refill_queues() -> None:
        while True:
            need_cache = args.cache_hit_runtimes - (len(cache_ready) + sum(1 for task in active_tasks if getattr(task, "_mode", "") == "cache_hit"))
            need_network = network_capacity - (len(network_ready) + sum(1 for task in active_tasks if getattr(task, "_mode", "") == "network_bound"))
            if need_cache <= 0 and need_network <= 0:
                return
            bucket = next_bucket()
            if bucket is None:
                return
            planned_job = await build_task_job(bucket)
            enqueue_planned_job(planned_job)

    async def handle_released_jobs(jobs: list[PlannedTaskJob]) -> None:
        for planned_job in jobs:
            planned_job.predicted_mode, planned_job.cold_urls = route_mode_for_urls(
                planned_job.planned_urls,
                planner_ctx.cache_manager.get_cached,
            )
            planned_job.claimed_urls = []
            planned_job.waiting_urls = []
            enqueue_planned_job(planned_job)

    async def run_cache_job(slot: Any, planned_job: PlannedTaskJob) -> dict[str, Any]:
        try:
            compatible, compatibility_reason = is_cache_hit_replay_compatible(
                planned_job,
                compatible_templates=compatible_templates,
                allowed_actions=allowed_replay_actions,
            )
            if not compatible and args.cache_hit_execution_mode != "legacy_runtime":
                adapter = LiveWebArenaAdapter(planner_ctx.config)
                try:
                    result = await adapter.execute_prepared_task(
                        planned_job.task_spec,
                        planned_job.plan,
                        strict_cache_only=True,
                        cache_manager=planner_ctx.cache_manager,
                    )
                finally:
                    await adapter.close()
                validation = result.validation_summary
                meta = {
                    "task_id": planned_job.task_spec.task_id,
                    "seed": planned_job.task_spec.seed,
                    "bucket": planned_job.job.bucket,
                    "combo_templates": planned_job.job.combo_templates,
                    "templates": [subtask.template_name for subtask in planned_job.task_spec.subtasks],
                    "plugins": [subtask.plugin_name for subtask in planned_job.task_spec.subtasks],
                    "required_plugins": list(planned_job.required_plugins),
                    "cache_hot": True,
                    "score": None if validation is None else float(validation.score),
                    "success": bool(validation is not None and validation.success and float(validation.score) >= 1.0),
                    "failure_reason": result.failure_reason,
                    "validation_failure_reason": None if validation is None else validation.failure_reason,
                    "summary": summarize_result(result),
                    "job_id": planned_job.job.job_id,
                    "cache_hit_execution_mode": "legacy_runtime_fallback",
                    "cache_replay_compatibility_reason": compatibility_reason,
                }
                return {
                    "slot": slot,
                    "planned_job": planned_job,
                    "meta": meta,
                    "solved": {"task": planned_job.task_spec, "result": result} if meta["success"] and is_online_export_allowed(planned_job.task_spec, result, min_score=1.0) else None,
                }

            if args.cache_hit_execution_mode == "legacy_runtime":
                adapter = await slot.get_adapter()
                result = await adapter.execute_prepared_task(
                    planned_job.task_spec,
                    planned_job.plan,
                    strict_cache_only=True,
                    cache_manager=planner_ctx.cache_manager,
                )
                comparison = None
                selected_result = result
            else:
                executor = await slot.get_executor()
                replay_result = await executor.execute_prepared_task(planned_job.task_spec, planned_job.plan)
                if replay_result.failure_reason == "cache_miss_reclassified":
                    return {
                        "slot": slot,
                        "planned_job": planned_job,
                        "meta": {
                            "task_id": planned_job.task_spec.task_id,
                            "seed": planned_job.task_spec.seed,
                            "bucket": planned_job.job.bucket,
                            "combo_templates": planned_job.job.combo_templates,
                            "templates": [subtask.template_name for subtask in planned_job.task_spec.subtasks],
                            "plugins": [subtask.plugin_name for subtask in planned_job.task_spec.subtasks],
                            "required_plugins": list(planned_job.required_plugins),
                            "cache_hot": True,
                            "score": None,
                            "success": False,
                            "failure_reason": replay_result.failure_reason,
                            "validation_failure_reason": None,
                            "summary": summarize_result(replay_result),
                            "job_id": planned_job.job.job_id,
                            "cache_hit_execution_mode": args.cache_hit_execution_mode,
                            "cache_replay_compatibility_reason": compatibility_reason,
                        },
                        "solved": None,
                    }
                comparison = None
                selected_result = replay_result
                if args.cache_hit_execution_mode == "shadow_compare":
                    adapter = LiveWebArenaAdapter(planner_ctx.config)
                    try:
                        slow_result = await adapter.execute_prepared_task(
                            planned_job.task_spec,
                            planned_job.plan,
                            strict_cache_only=True,
                            cache_manager=planner_ctx.cache_manager,
                        )
                    finally:
                        await adapter.close()
                    comparison = compare_cache_hit_results(planned_job.task_spec, replay_result, slow_result)
                    selected_result = replay_result if comparison["consistent"] else slow_result
        except Exception as exc:
            await slot.restart()
            return {
                "slot": slot,
                "planned_job": planned_job,
                "exception": repr(exc),
            }

        validation = selected_result.validation_summary
        meta = {
            "task_id": planned_job.task_spec.task_id,
            "seed": planned_job.task_spec.seed,
            "bucket": planned_job.job.bucket,
            "combo_templates": planned_job.job.combo_templates,
            "templates": [subtask.template_name for subtask in planned_job.task_spec.subtasks],
            "plugins": [subtask.plugin_name for subtask in planned_job.task_spec.subtasks],
            "required_plugins": list(planned_job.required_plugins),
            "cache_hot": True,
            "score": None if validation is None else float(validation.score),
            "success": bool(validation is not None and validation.success and float(validation.score) >= 1.0),
            "failure_reason": selected_result.failure_reason,
            "validation_failure_reason": None if validation is None else validation.failure_reason,
            "summary": summarize_result(selected_result),
            "job_id": planned_job.job.job_id,
            "cache_hit_execution_mode": args.cache_hit_execution_mode,
            "cache_replay_compatibility_reason": compatibility_reason,
        }
        return {
            "slot": slot,
            "planned_job": planned_job,
            "meta": meta,
            "comparison": comparison,
            "solved": {"task": planned_job.task_spec, "result": selected_result} if meta["success"] and is_online_export_allowed(planned_job.task_spec, selected_result, min_score=1.0) else None,
        }

    async def run_with_slot(slot: AdapterSlot, planned_job: PlannedTaskJob) -> dict[str, Any]:
        adapter = await slot.get_adapter()
        mode = planned_job.predicted_mode
        try:
            result = await adapter.execute_prepared_task(
                planned_job.task_spec,
                planned_job.plan,
                strict_cache_only=(mode == "cache_hit"),
                cache_manager=planner_ctx.cache_manager,
            )
            validation = result.validation_summary
            meta = {
                "task_id": planned_job.task_spec.task_id,
                "seed": planned_job.task_spec.seed,
                "bucket": planned_job.job.bucket,
                "combo_templates": planned_job.job.combo_templates,
                "templates": [subtask.template_name for subtask in planned_job.task_spec.subtasks],
                "plugins": [subtask.plugin_name for subtask in planned_job.task_spec.subtasks],
                "required_plugins": list(planned_job.required_plugins),
                "cache_hot": mode == "cache_hit",
                "score": None if validation is None else float(validation.score),
                "success": bool(validation is not None and validation.success and float(validation.score) >= 1.0),
                "failure_reason": result.failure_reason,
                "validation_failure_reason": None if validation is None else validation.failure_reason,
                "summary": summarize_result(result),
                "job_id": planned_job.job.job_id,
            }
            return {
                "slot": slot,
                "planned_job": planned_job,
                "meta": meta,
                "solved": {"task": planned_job.task_spec, "result": result} if meta["success"] and is_online_export_allowed(planned_job.task_spec, result, min_score=1.0) else None,
            }
        except Exception as exc:
            await slot.restart()
            return {
                "slot": slot,
                "planned_job": planned_job,
                "exception": repr(exc),
            }

    def dispatch_cache() -> None:
        while cache_ready and cache_pool:
            planned_job = cache_ready.popleft()
            slot = cache_pool.popleft()
            task = asyncio.create_task(run_cache_job(slot, planned_job))
            task._mode = "cache_hit"  # type: ignore[attr-defined]
            task._slot = slot  # type: ignore[attr-defined]
            active_tasks.add(task)

    def dispatch_network() -> None:
        while network_ready and network_pool:
            idx = pick_dispatchable_network_index(list(network_ready), counters["running_by_plugin"], NETWORK_PLUGIN_LIMITS)
            if idx is None:
                return
            planned_job = network_ready[idx]
            del network_ready[idx]
            slot = network_pool.popleft()
            for plugin in planned_job.required_plugins:
                counters["running_by_plugin"][plugin] += 1
            task = asyncio.create_task(run_with_slot(slot, planned_job))
            task._mode = "network_bound"  # type: ignore[attr-defined]
            task._slot = slot  # type: ignore[attr-defined]
            task._plugins = list(planned_job.required_plugins)  # type: ignore[attr-defined]
            active_tasks.add(task)

    async def persist_progress() -> None:
        _json_dump(
            progress_path,
            _progress_payload(
                counters,
                cache_queue_size=len(cache_ready),
                network_queue_size=len(network_ready),
                running_cache=sum(1 for task in active_tasks if getattr(task, "_mode", "") == "cache_hit"),
                running_network=sum(1 for task in active_tasks if getattr(task, "_mode", "") == "network_bound"),
                cache_capacity=args.cache_hit_runtimes,
                network_capacity=network_capacity,
                warm_registry=warm_registry,
            ),
        )

    async def persist_consistency_report() -> None:
        _json_dump(
            consistency_report_path,
            {
                "execution_mode": args.cache_hit_execution_mode,
                "checked": counters["consistency_checked"],
                "passed": counters["consistency_passed"],
                "failed": counters["consistency_failed"],
                "diff_taxonomy": dict(counters["consistency_diff_taxonomy"]),
                "rows": consistency_rows[-200:],
            },
        )

    try:
        await refill_queues()
        dispatch_cache()
        dispatch_network()
        await persist_progress()

        while not all(bucket_done(bucket) for bucket in target_counts):
            if counters["failures"] > args.max_failures:
                raise RuntimeError(f"Too many failures: {counters['failures']}")
            if not active_tasks:
                await refill_queues()
                dispatch_cache()
                dispatch_network()
                if not active_tasks:
                    raise RuntimeError("Scheduler made no progress and no active runtimes remain")
            done, _ = await asyncio.wait(active_tasks, return_when=asyncio.FIRST_COMPLETED)
            for finished in done:
                active_tasks.discard(finished)
                mode = getattr(finished, "_mode", "")
                slot = getattr(finished, "_slot", None)
                plugins = getattr(finished, "_plugins", [])
                if mode == "network_bound":
                    for plugin in plugins:
                        counters["running_by_plugin"][plugin] -= 1
                payload = finished.result()
                planned_job: PlannedTaskJob = payload["planned_job"]
                scheduled_keys.discard((int(planned_job.task_spec.task_id), int(planned_job.task_spec.seed)))
                counters["completed_attempts"] += 1
                counters["attempts_by_cache_mode"][mode] += 1
                comparison = payload.get("comparison")
                if comparison is not None:
                    counters["consistency_checked"] += 1
                    if comparison.get("consistent"):
                        counters["consistency_passed"] += 1
                    else:
                        counters["consistency_failed"] += 1
                        for key, count in (comparison.get("diff_taxonomy") or {}).items():
                            counters["consistency_diff_taxonomy"][key] += int(count)
                    consistency_rows.append(
                        {
                            "task_id": planned_job.task_spec.task_id,
                            "seed": planned_job.task_spec.seed,
                            "templates": [subtask.template_name for subtask in planned_job.task_spec.subtasks],
                            "consistent": bool(comparison.get("consistent")),
                            "diff_taxonomy": comparison.get("diff_taxonomy", {}),
                            "diffs": comparison.get("diffs", []),
                        }
                    )

                released_jobs: list[PlannedTaskJob] = []
                if mode == "cache_hit":
                    cache_pool.append(slot)
                else:
                    network_pool.append(slot)

                if "exception" in payload:
                    counters["runtime_restarts"] += 1
                    if planned_job.job.retry_count < 1:
                        planned_job.job.retry_count += 1
                        if mode == "cache_hit":
                            cache_ready.appendleft(planned_job)
                        else:
                            released_jobs = warm_registry.complete_claims(planned_job, ready_urls=[], failed_urls=planned_job.claimed_urls)
                            planned_job.claimed_urls = []
                            network_ready.appendleft(planned_job)
                    else:
                        counters["failures"] += 1
                        counters["failure_taxonomy"]["runtime_exception"] += 1
                    await handle_released_jobs(released_jobs)
                    await refill_queues()
                    dispatch_cache()
                    dispatch_network()
                    await persist_progress()
                    await persist_consistency_report()
                    continue

                meta = payload["meta"]
                solved = payload["solved"]
                result = None if solved is None else solved["result"]

                if mode == "cache_hit" and meta["failure_reason"] == "cache_miss_reclassified":
                    counters["misclassified_cache_hit_count"] += 1
                    planned_job.predicted_mode = "network_bound"
                    planned_job.cold_urls = route_mode_for_urls(planned_job.planned_urls, planner_ctx.cache_manager.get_cached)[1]
                    enqueue_planned_job(planned_job)
                    await refill_queues()
                    dispatch_cache()
                    dispatch_network()
                    await persist_progress()
                    await persist_consistency_report()
                    continue

                if mode == "network_bound":
                    ready_urls = [
                        url for url in planned_job.claimed_urls
                        if planner_ctx.cache_manager.get_cached(url) is not None and planner_ctx.cache_manager.get_cached(url).is_complete()
                    ]
                    failed_urls = [url for url in planned_job.claimed_urls if url not in ready_urls]
                    released_jobs = warm_registry.complete_claims(planned_job, ready_urls=ready_urls, failed_urls=failed_urls)
                    await handle_released_jobs(released_jobs)

                if solved is not None and result is not None:
                    export_trajectory_jsonl(trajectory_path, solved["task"], result)
                    export_sft_jsonl(sft_path, solved["task"], result)
                    existing_success_keys.add((int(planned_job.task_spec.task_id), int(planned_job.task_spec.seed)))
                    counters["success_by_bucket"][planned_job.job.bucket] += 1
                    counters["success_by_template_combo"][_combo_key(planned_job.job.combo_templates)] += 1
                    counters["success_by_cache_mode"][mode] += 1
                    success_payloads.append(meta)
                else:
                    with failure_path.open("a", encoding="utf-8") as f:
                        f.write(json.dumps(meta, ensure_ascii=False) + "\n")
                    counters["failures"] += 1
                    counters["failure_taxonomy"][_failure_reason(meta)] += 1

                await refill_queues()
                dispatch_cache()
                dispatch_network()
                await persist_progress()
                await persist_consistency_report()
    finally:
        await asyncio.gather(*(slot.shutdown() for slot in list(cache_pool) + list(network_pool)), return_exceptions=True)
        for task in list(active_tasks):
            task.cancel()
        if active_tasks:
            await asyncio.gather(*active_tasks, return_exceptions=True)

    _json_dump(
        summary_path,
        {
            **_progress_payload(
                counters,
                cache_queue_size=len(cache_ready),
                network_queue_size=len(network_ready),
                running_cache=0,
                running_network=0,
                cache_capacity=args.cache_hit_runtimes,
                network_capacity=network_capacity,
                warm_registry=warm_registry,
            ),
            "output_root": str(output_root),
            "success_payload_preview": success_payloads[:20],
        },
    )
    await persist_consistency_report()
    print(
        json.dumps(
            {
                "output_root": str(output_root),
                "success_by_bucket": dict(counters["success_by_bucket"]),
                "failures": counters["failures"],
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
