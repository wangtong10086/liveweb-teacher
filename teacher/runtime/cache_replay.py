"""Cache-hit replay execution and consistency comparison helpers."""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from dataclasses import dataclass
from html import unescape
from pathlib import Path
from typing import Any

from teacher.bridge import ArenaValidatorBridge, TaskRegistryBridge
from teacher.bridge._imports import ensure_arena_on_path
from teacher.core.config import TeacherConfig
from teacher.core.types import (
    BrowserAction,
    CompositePlan,
    Observation,
    SolveResult,
    TeacherTaskSpec,
    TrajectoryEvent,
)
from teacher.exporter.sft_jsonl import solve_result_to_sft_record


def _normalize_prompt(value: str | None) -> str:
    return "" if value is None else value.replace("\r\n", "\n").rstrip()


def _normalize_tree(value: str | None) -> str:
    return "" if value is None else value.rstrip()


def _normalize_url(url: str) -> str:
    ensure_arena_on_path(TeacherConfig())
    from liveweb_arena.core.cache import normalize_url

    return normalize_url(url)


def _trajectory_signature(result: SolveResult) -> list[dict[str, Any]]:
    return [
        {
            "step_num": event.step_num,
            "action_type": None if event.action is None else event.action.action_type,
            "params": {} if event.action is None else dict(event.action.params),
            "prompt": _normalize_prompt(event.prompt),
            "url": event.observation.url,
            "title": event.observation.title,
            "accessibility_tree": _normalize_tree(event.observation.accessibility_tree),
            "action_result": event.action_result,
        }
        for event in result.trajectory
    ]


def compare_cache_hit_results(task: TeacherTaskSpec, fast_result: SolveResult, slow_result: SolveResult) -> dict[str, Any]:
    """Compare replay and runtime results at the protocol/export boundary."""
    fast_record = solve_result_to_sft_record(task, fast_result)
    slow_record = solve_result_to_sft_record(task, slow_result)
    diffs: list[dict[str, Any]] = []
    taxonomy: Counter[str] = Counter()

    def add_diff(kind: str, fast: Any, slow: Any) -> None:
        taxonomy[kind] += 1
        diffs.append({"kind": kind, "fast": fast, "slow": slow})

    if fast_record["messages"][0] != slow_record["messages"][0]:
        add_diff("system_prompt", fast_record["messages"][0], slow_record["messages"][0])
    if fast_record["tools"] != slow_record["tools"]:
        add_diff("tools", fast_record["tools"], slow_record["tools"])
    if fast_result.final_answer != slow_result.final_answer:
        add_diff("final_answer", fast_result.final_answer, slow_result.final_answer)

    fast_validation = None if fast_result.validation_summary is None else {
        "success": bool(fast_result.validation_summary.success),
        "score": float(fast_result.validation_summary.score),
        "failure_reason": fast_result.validation_summary.failure_reason,
    }
    slow_validation = None if slow_result.validation_summary is None else {
        "success": bool(slow_result.validation_summary.success),
        "score": float(slow_result.validation_summary.score),
        "failure_reason": slow_result.validation_summary.failure_reason,
    }
    if fast_validation != slow_validation:
        add_diff("validation_summary", fast_validation, slow_validation)

    if fast_result.failure_reason != slow_result.failure_reason:
        add_diff("failure_reason", fast_result.failure_reason, slow_result.failure_reason)

    fast_gt_keys = sorted(fast_result.stats.get("gt_collected_api_keys", []))
    slow_gt_keys = sorted(slow_result.stats.get("gt_collected_api_keys", []))
    if fast_gt_keys != slow_gt_keys:
        add_diff("gt_collected_api_keys", fast_gt_keys, slow_gt_keys)

    fast_sig = _trajectory_signature(fast_result)
    slow_sig = _trajectory_signature(slow_result)
    if fast_sig != slow_sig:
        add_diff("trajectory_signature", fast_sig, slow_sig)

    return {
        "consistent": not diffs,
        "diffs": diffs,
        "diff_taxonomy": dict(taxonomy),
        "fast_gt_collected_api_keys": fast_gt_keys,
        "slow_gt_collected_api_keys": slow_gt_keys,
    }


def _extract_title_from_html(html: str, accessibility_tree: str) -> str:
    ensure_arena_on_path(TeacherConfig())
    from liveweb_arena.core.gt_collector import GTCollector

    taostats_match = re.search(r"([0-9.]+\s*[·•]\s*SN\d+\s*[·•]\s*[^\n]+?\s*[·•]\s*taostats)", accessibility_tree, flags=re.IGNORECASE)
    if taostats_match:
        return re.sub(r"\s+", " ", taostats_match.group(1)).strip()

    content_title = GTCollector([])._extract_title_from_content(accessibility_tree) if accessibility_tree else None
    match = re.search(r"<title>(.*?)</title>", html, flags=re.IGNORECASE | re.DOTALL)
    if match:
        html_title = re.sub(r"\s+", " ", unescape(match.group(1))).strip()
        if content_title and html_title.lower() in {"taostats"}:
            return content_title
        return html_title
    if content_title:
        return content_title
    first_line = accessibility_tree.splitlines()[0].strip() if accessibility_tree else ""
    return first_line if first_line and not first_line.startswith("...") else ""


def _format_cached_accessibility_tree(raw_tree: str) -> str:
    ensure_arena_on_path(TeacherConfig())
    from liveweb_arena.core.browser import MAX_CONTENT_LENGTH

    full_content = raw_tree or ""
    total_len = len(full_content)
    if total_len > MAX_CONTENT_LENGTH:
        end = min(MAX_CONTENT_LENGTH, total_len)
        content = full_content[:end]
        prefix = "... (content below, use view_more direction=down to see)\n"
        suffix = "\n\n[Page content truncated - use view_more action to see more content]"
        return prefix + content + suffix
    return full_content + "\n\n[Page content complete - no need to scroll]"


@dataclass
class CacheReplayExecutor:
    """Replay cache-complete canonical plans without browser/runtime bringup."""

    config: TeacherConfig | None = None
    bridge: TaskRegistryBridge | None = None
    validator: ArenaValidatorBridge | None = None
    cache_manager: Any = None

    def __post_init__(self) -> None:
        self.config = self.config or TeacherConfig()
        self.bridge = self.bridge or TaskRegistryBridge(self.config)
        self.validator = self.validator or ArenaValidatorBridge(self.config)
        ensure_arena_on_path(self.config)
        from env import _find_plugin_for_url  # type: ignore
        from liveweb_arena.core.agent_protocol import FunctionCallingProtocol
        from liveweb_arena.core.gt_collector import GTCollector, set_current_gt_collector
        from liveweb_arena.core.models import BrowserAction as ArenaBrowserAction
        from liveweb_arena.core.models import BrowserObservation, TrajectoryStep

        self._find_plugin_for_url = _find_plugin_for_url
        self._FunctionCallingProtocol = FunctionCallingProtocol
        self._GTCollector = GTCollector
        self._set_current_gt_collector = set_current_gt_collector
        self._ArenaBrowserAction = ArenaBrowserAction
        self._BrowserObservation = BrowserObservation
        self._TrajectoryStep = TrajectoryStep

        if self.cache_manager is None:
            from liveweb_arena.core.cache import CacheManager

            cache_dir = Path(
                os.environ.get("LIVEWEB_CACHE_DIR")
                or (self.config.arena_path / ".cache" / "liveweb")
            )
            self.cache_manager = CacheManager(cache_dir)

    @staticmethod
    def cached_page_to_observation(url: str, cached_page: Any) -> Observation:
        formatted_tree = _format_cached_accessibility_tree(getattr(cached_page, "accessibility_tree", "") or "")
        return Observation(
            url=url,
            title=_extract_title_from_html(getattr(cached_page, "html", "") or "", getattr(cached_page, "accessibility_tree", "") or ""),
            accessibility_tree=formatted_tree,
            raw={"raw_type": type(cached_page).__name__},
        )

    @staticmethod
    async def replay_cached_visit(url: str, cached_page: Any, gt_collector: Any) -> None:
        await gt_collector.on_page_visit(
            url,
            getattr(cached_page, "accessibility_tree", "") or "",
            api_data=getattr(cached_page, "api_data", None),
        )

    def can_replay(self, task_spec: TeacherTaskSpec, composite_plan: CompositePlan) -> tuple[bool, str | None]:
        template_names = {subtask.template_name for subtask in task_spec.subtasks}
        if not template_names.issubset(self.config.cache_hit_compatible_templates):
            return False, "template_not_whitelisted"
        allowed_actions = set(self.config.cache_hit_replay_allowed_actions)
        for planned in composite_plan.actions:
            if planned.action.action_type not in allowed_actions:
                return False, f"unsupported_action:{planned.action.action_type}"
        for planned in composite_plan.actions:
            if planned.action.action_type != "goto":
                continue
            url = str(planned.action.params.get("url", "")).strip()
            cached = self.cache_manager.get_cached(_normalize_url(url))
            if cached is None:
                return False, "cache_missing"
            if not cached.is_complete():
                return False, "cache_incomplete"
            if not getattr(cached, "accessibility_tree", ""):
                return False, "cache_missing_accessibility_tree"
        return True, None

    async def execute_prepared_task(self, task_spec: TeacherTaskSpec, composite_plan: CompositePlan) -> SolveResult:
        allowed, reason = self.can_replay(task_spec, composite_plan)
        if not allowed:
            return SolveResult(
                success=False,
                final_answer={},
                trajectory=[],
                evidence_urls=[],
                stats={
                    "trajectory_steps": 0,
                    "cache_replay": True,
                    "cache_replay_ineligible_reason": reason,
                },
                failure_reason="cache_replay_ineligible",
                validation_summary=None,
                plan=composite_plan,
            )

        arena_task = await self.bridge.build_arena_task(task_spec.task_id, task_spec.seed)
        protocol = self._FunctionCallingProtocol(strict_compat=True)
        system_prompt = protocol.build_system_prompt(arena_task)
        gt_collector = self._GTCollector(subtasks=arena_task.subtasks, task_manager=self.bridge.task_manager)
        self._set_current_gt_collector(gt_collector)

        current_obs = self._BrowserObservation(
            url="about:blank",
            title="Blocked",
            accessibility_tree="[Navigation was blocked. The URL may be restricted. Try using the main website instead of API endpoints.]",
        )
        max_steps = max(30, sum(subtask.expected_steps for subtask in arena_task.subtasks))
        arena_trajectory: list[Any] = []
        trajectory: list[TrajectoryEvent] = []
        evidence_urls: list[str] = []
        try:
            for planned in composite_plan.actions:
                prompt = protocol.build_step_prompt(
                    current_obs,
                    arena_trajectory,
                    len(arena_trajectory) + 1,
                    max_steps,
                )
                action_type = planned.action.action_type
                if action_type == "goto":
                    url = str(planned.action.params.get("url", "")).strip()
                    cached_page = self.cache_manager.get_cached(_normalize_url(url))
                    if cached_page is None or not cached_page.is_complete():
                        return SolveResult(
                            success=False,
                            final_answer={},
                            trajectory=trajectory,
                            evidence_urls=sorted(set(evidence_urls)),
                            stats={
                                "trajectory_steps": len(trajectory),
                                "cache_miss_reclassified": True,
                                "arena_system_prompt": system_prompt,
                                "prompt_serialization_mode": "arena_protocol",
                                "cache_replay": True,
                            },
                            failure_reason="cache_miss_reclassified",
                            validation_summary=None,
                            plan=composite_plan,
                        )
                    current_summary = self.cached_page_to_observation(url, cached_page)
                    await self.replay_cached_visit(url, cached_page, gt_collector)
                    current_obs = self._BrowserObservation(
                        url=current_summary.url,
                        title=current_summary.title,
                        accessibility_tree=current_summary.accessibility_tree,
                    )
                    action_result = "Success"
                    evidence_urls.append(url)
                elif action_type == "wait":
                    current_summary = Observation(
                        url=current_obs.url,
                        title=current_obs.title,
                        accessibility_tree=current_obs.accessibility_tree,
                        raw={"raw_type": "ReplayWait"},
                    )
                    action_result = "Success"
                else:
                    return SolveResult(
                        success=False,
                        final_answer={},
                        trajectory=trajectory,
                        evidence_urls=sorted(set(evidence_urls)),
                        stats={
                            "trajectory_steps": len(trajectory),
                            "arena_system_prompt": system_prompt,
                            "prompt_serialization_mode": "arena_protocol",
                            "cache_replay": True,
                            "cache_replay_ineligible_reason": f"unsupported_action:{action_type}",
                        },
                        failure_reason="cache_replay_ineligible",
                        validation_summary=None,
                        plan=composite_plan,
                    )

                event = TrajectoryEvent(
                    step_num=len(trajectory),
                    action=BrowserAction(action_type=action_type, params=dict(planned.action.params)),
                    observation=current_summary,
                    action_result=action_result,
                    prompt=prompt,
                )
                trajectory.append(event)
                arena_trajectory.append(
                    self._TrajectoryStep(
                        step_num=event.step_num,
                        observation=self._BrowserObservation(
                            url=event.observation.url,
                            title=event.observation.title,
                            accessibility_tree=event.observation.accessibility_tree,
                        ),
                        action=self._ArenaBrowserAction(action_type=action_type, params=dict(planned.action.params)),
                        action_result=action_result,
                        prompt=prompt,
                    )
                )

            final_answer = await self.validator.build_oracle_answers(task_spec, gt_collector=gt_collector)
            gt_keys = sorted(getattr(gt_collector, "get_collected_api_data", lambda: {})().keys())
            result = SolveResult(
                success=False,
                final_answer=final_answer,
                trajectory=trajectory,
                evidence_urls=sorted(set(evidence_urls)),
                stats={
                    "trajectory_steps": len(trajectory),
                    "arena_system_prompt": system_prompt,
                    "prompt_serialization_mode": "arena_protocol",
                    "cache_replay": True,
                    "gt_collected_api_keys": gt_keys,
                },
                failure_reason=None,
                validation_summary=None,
                plan=composite_plan,
            )
            result.validation_summary = await self.validator.validate(task_spec, result, gt_collector=gt_collector)
            result.success = bool(result.validation_summary.success)
            if not result.success:
                result.failure_reason = result.validation_summary.failure_reason or "teacher_validation_failed"
            return result
        finally:
            self._set_current_gt_collector(None)
            if hasattr(gt_collector, "cleanup"):
                gt_collector.cleanup()
