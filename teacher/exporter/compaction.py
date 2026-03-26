"""Export-time trajectory compaction helpers."""

from __future__ import annotations

from dataclasses import replace

from teacher.bridge._imports import ensure_arena_on_path
from teacher.core.config import TeacherConfig
from teacher.core.types import BrowserAction, Observation, SolveResult, TeacherTaskSpec, TrajectoryEvent


def _initial_observation():
    return Observation(
        url="about:blank",
        title="Blocked",
        accessibility_tree="[Navigation was blocked. The URL may be restricted. Try using the main website instead of API endpoints.]",
        raw={"raw_type": "ReplayInitialObservation"},
    )


def compact_teacher_result(task: TeacherTaskSpec, result: SolveResult) -> SolveResult:
    """Drop wait actions from exported teacher trajectories and recompute prompts."""
    keep_events = [
        event for event in result.trajectory
        if not (event.action is not None and event.action.action_type == "wait")
    ]
    if len(keep_events) == len(result.trajectory):
        return result

    cfg = TeacherConfig()
    ensure_arena_on_path(cfg)
    from liveweb_arena.core.agent_protocol import FunctionCallingProtocol
    from liveweb_arena.core.models import BrowserAction as ArenaBrowserAction
    from liveweb_arena.core.models import BrowserObservation, TrajectoryStep

    protocol = FunctionCallingProtocol(strict_compat=True)
    current_obs = BrowserObservation(
        url=_initial_observation().url,
        title=_initial_observation().title,
        accessibility_tree=_initial_observation().accessibility_tree,
    )
    max_steps = max(30, sum(subtask.expected_steps for subtask in task.subtasks))
    arena_trajectory: list[TrajectoryStep] = []
    compacted: list[TrajectoryEvent] = []
    evidence_urls: list[str] = []

    for idx, event in enumerate(keep_events):
        prompt = protocol.build_step_prompt(
            current_obs,
            arena_trajectory,
            len(arena_trajectory) + 1,
            max_steps,
        )
        observation = Observation(
            url=event.observation.url,
            title=event.observation.title,
            accessibility_tree=event.observation.accessibility_tree,
            raw=dict(event.observation.raw),
        )
        action = None if event.action is None else BrowserAction(
            action_type=event.action.action_type,
            params=dict(event.action.params),
        )
        compact_event = TrajectoryEvent(
            step_num=idx,
            action=action,
            observation=observation,
            action_result=event.action_result,
            prompt=prompt,
            raw_response=event.raw_response,
        )
        compacted.append(compact_event)
        if observation.url and observation.url != "about:blank":
            evidence_urls.append(observation.url)
        current_obs = BrowserObservation(
            url=observation.url,
            title=observation.title,
            accessibility_tree=observation.accessibility_tree,
        )
        arena_action = None if action is None else ArenaBrowserAction(
            action_type=action.action_type,
            params=dict(action.params),
        )
        arena_trajectory.append(
            TrajectoryStep(
                step_num=compact_event.step_num,
                observation=current_obs,
                action=arena_action,
                action_result=compact_event.action_result,
                prompt=compact_event.prompt,
                raw_response=compact_event.raw_response,
            )
        )

    stats = dict(result.stats)
    stats["trajectory_steps"] = len(compacted)
    stats["wait_actions_removed"] = len(result.trajectory) - len(compacted)
    return replace(
        result,
        trajectory=compacted,
        evidence_urls=sorted(set(evidence_urls)) if evidence_urls else list(result.evidence_urls),
        stats=stats,
    )
