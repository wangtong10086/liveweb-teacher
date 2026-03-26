"""Teacher dataset generation helpers."""

from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass, field
from typing import Iterable, Sequence

from teacher.bridge._imports import ensure_arena_on_path
from teacher.core.config import TeacherConfig
from teacher.core.types import PlannedTaskJob


def _task_registry_cls():
    ensure_arena_on_path(TeacherConfig())
    from liveweb_arena.core.task_registry import TaskRegistry

    return TaskRegistry


def _normalize_url(url: str) -> str:
    ensure_arena_on_path(TeacherConfig())
    from liveweb_arena.core.cache import normalize_url

    return normalize_url(url)


SEED_STRIDE = 73
SEED_OFFSET_MULTIPLIER = 17


def _seeds_per_num_task() -> int:
    return _task_registry_cls().TASK_IDS_PER_COMBO // 4


@dataclass(frozen=True)
class ComboSpec:
    combo_index: int
    template_names: tuple[str, ...]


@dataclass
class WarmRegistryStats:
    warming_urls: int = 0
    ready_urls: int = 0
    failed_urls: int = 0
    waiting_jobs: int = 0

    def to_dict(self) -> dict[str, int]:
        return {
            "warming_urls": self.warming_urls,
            "ready_urls": self.ready_urls,
            "failed_urls": self.failed_urls,
            "waiting_jobs": self.waiting_jobs,
        }


@dataclass
class _WarmEntry:
    status: str
    owner_job_id: str | None = None
    subscribers: set[str] = field(default_factory=set)


class URLWarmRegistry:
    """Deduplicate cold URL warming across tasks."""

    def __init__(self) -> None:
        self._entries: dict[str, _WarmEntry] = {}
        self._job_waits: dict[str, set[str]] = {}
        self._waiting_jobs: dict[str, PlannedTaskJob] = {}

    def register(self, planned_job: PlannedTaskJob) -> tuple[list[str], list[str]]:
        cold_urls = [_normalize_url(url) for url in planned_job.cold_urls if url]
        waiting_urls = [
            url
            for url in cold_urls
            if (entry := self._entries.get(url)) is not None
            and entry.status == "warming"
            and entry.owner_job_id != planned_job.job.job_id
        ]
        if waiting_urls:
            wait_set = set(waiting_urls)
            self._job_waits[planned_job.job.job_id] = wait_set
            self._waiting_jobs[planned_job.job.job_id] = planned_job
            for url in waiting_urls:
                entry = self._entries.setdefault(url, _WarmEntry(status="warming"))
                entry.subscribers.add(planned_job.job.job_id)
            return [], waiting_urls

        claimed_urls: list[str] = []
        for url in cold_urls:
            entry = self._entries.get(url)
            if entry is None or entry.status != "warming":
                self._entries[url] = _WarmEntry(status="warming", owner_job_id=planned_job.job.job_id)
                claimed_urls.append(url)
        return claimed_urls, []

    def complete_claims(
        self,
        planned_job: PlannedTaskJob,
        *,
        ready_urls: Sequence[str],
        failed_urls: Sequence[str] = (),
    ) -> list[PlannedTaskJob]:
        ready_set = {_normalize_url(url) for url in ready_urls if url}
        failed_set = {_normalize_url(url) for url in failed_urls if url}
        released: list[PlannedTaskJob] = []

        for url in planned_job.claimed_urls:
            normalized = _normalize_url(url)
            entry = self._entries.get(normalized)
            if entry is None:
                continue
            entry.status = "ready" if normalized in ready_set else "failed"
            entry.owner_job_id = None
            subscribers = list(entry.subscribers)
            entry.subscribers.clear()
            for job_id in subscribers:
                waits = self._job_waits.get(job_id)
                if waits is None:
                    continue
                waits.discard(normalized)
                if not waits:
                    self._job_waits.pop(job_id, None)
                    waiting_job = self._waiting_jobs.pop(job_id, None)
                    if waiting_job is not None:
                        waiting_job.waiting_urls = []
                        released.append(waiting_job)
        return released

    def stats(self) -> WarmRegistryStats:
        counts = Counter(entry.status for entry in self._entries.values())
        return WarmRegistryStats(
            warming_urls=int(counts.get("warming", 0)),
            ready_urls=int(counts.get("ready", 0)),
            failed_urls=int(counts.get("failed", 0)),
            waiting_jobs=len(self._waiting_jobs),
        )


def enumerate_trainable_combos(
    trainable_templates: set[str],
    num_subtasks: int,
    *,
    exact_combo_size: bool = True,
) -> list[ComboSpec]:
    """Return combo specs that are safe to sample for a given `num_subtasks`."""
    TaskRegistry = _task_registry_cls()
    TaskRegistry._ensure_initialized()  # noqa: SLF001
    combos: list[ComboSpec] = []
    for combo_index, template_ids in enumerate(TaskRegistry._combinations):  # noqa: SLF001
        template_names = tuple(TaskRegistry.TEMPLATES[tid][1] for tid in template_ids)
        if not set(template_names).issubset(trainable_templates):
            continue
        if exact_combo_size and len(template_names) != num_subtasks:
            continue
        if not exact_combo_size and len(template_names) < num_subtasks:
            continue
        combos.append(ComboSpec(combo_index=combo_index, template_names=template_names))
    return combos


def build_task_id(combo_index: int, num_subtasks: int, use_index: int) -> int:
    """Build a task_id with deterministic variation and requested `num_subtasks`."""
    TaskRegistry = _task_registry_cls()
    if num_subtasks not in {1, 2, 3, 4}:
        raise ValueError(f"num_subtasks must be 1-4, got {num_subtasks}")
    seed_slot = (use_index * SEED_STRIDE + combo_index * SEED_OFFSET_MULTIPLIER) % _seeds_per_num_task()
    variation_seed = (num_subtasks - 1) + 4 * seed_slot
    return combo_index * TaskRegistry.TASK_IDS_PER_COMBO + variation_seed + 1


class BalancedTaskStream:
    """Round-robin task sampler over eligible combos for one `num_subtasks` bucket."""

    def __init__(self, combos: Iterable[ComboSpec], num_subtasks: int):
        combo_list = list(combos)
        if not combo_list:
            raise ValueError(f"No eligible combos for num_subtasks={num_subtasks}")
        self._queue: deque[ComboSpec] = deque(sorted(combo_list, key=lambda item: (item.template_names, item.combo_index)))
        self._use_counts = {item.combo_index: 0 for item in combo_list}
        self.num_subtasks = num_subtasks

    def next(self) -> tuple[int, ComboSpec]:
        combo = self._queue[0]
        self._queue.rotate(-1)
        use_index = self._use_counts[combo.combo_index]
        self._use_counts[combo.combo_index] = use_index + 1
        task_id = build_task_id(combo.combo_index, self.num_subtasks, use_index)
        return task_id, combo


def route_mode_for_urls(planned_urls: Sequence[str], cache_lookup) -> tuple[str, list[str]]:
    cold_urls: list[str] = []
    for url in planned_urls:
        normalized = _normalize_url(url)
        cached = cache_lookup(normalized)
        if cached is None or not cached.is_complete():
            cold_urls.append(normalized)
    return ("cache_hit" if not cold_urls else "network_bound"), cold_urls


def is_cache_hit_replay_compatible(
    planned_job: PlannedTaskJob,
    *,
    compatible_templates: set[str],
    allowed_actions: set[str],
) -> tuple[bool, str | None]:
    template_names = {subtask.template_name for subtask in planned_job.task_spec.subtasks}
    if not template_names.issubset(compatible_templates):
        return False, "template_not_whitelisted"
    for planned in planned_job.plan.actions:
        if planned.action.action_type not in allowed_actions:
            return False, f"unsupported_action:{planned.action.action_type}"
    return True, None


def pick_dispatchable_network_index(
    jobs: Sequence[PlannedTaskJob],
    running_by_plugin: Counter,
    plugin_limits: dict[str, int],
) -> int | None:
    for index, job in enumerate(jobs):
        if all(running_by_plugin[plugin] < plugin_limits[plugin] for plugin in job.required_plugins):
            return index
    return None
