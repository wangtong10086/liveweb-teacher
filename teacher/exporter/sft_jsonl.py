"""Export teacher data to SFT JSONL using the arena protocol."""

from __future__ import annotations

import json
import os
from pathlib import Path

from teacher.bridge._imports import ensure_arena_on_path
from teacher.core.config import TeacherConfig
from teacher.core.types import SolveResult, TeacherTaskSpec, TrajectoryEvent
from teacher.exporter.compaction import compact_teacher_result

SLIME_RESPONSE_RULES = (
    "## Response Rules\n\n"
    "- You must use OpenAI function calling / tool calls for every action.\n"
    "- Do not output natural language explanations before or after a tool call.\n"
    "- Do not output chain-of-thought, hidden reasoning, analysis, or planning text.\n"
    "- Do not output think tags, tool_call XML tags, markdown code fences, or raw JSON in message text.\n"
    "- Your assistant message should contain only the tool call selected by the model.\n"
    "- If you have enough information, call the stop tool immediately with the final answers.\n"
    "- Never describe what you are about to do in text; just call the correct tool.\n\n"
)

SLIME_USER_TOOLCALL_SUFFIX = (
    "Return only a tool call. Do not output any text explanation, <think> block, XML tag, markdown, or raw JSON."
)

SLIME_EXTRA_TIPS = (
    "- Only visit allowed domains\n"
    "- Finish data collection for one subtask, then move on\n"
    "- Keep responses action-only; no commentary\n"
)


def _build_protocol():
    cfg = TeacherConfig()
    ensure_arena_on_path(cfg)
    from liveweb_arena.core.agent_protocol import FunctionCallingProtocol

    return FunctionCallingProtocol(strict_compat=True)


def _arena_trajectory_step(event: TrajectoryEvent):
    cfg = TeacherConfig()
    ensure_arena_on_path(cfg)
    from liveweb_arena.core.models import BrowserAction as ArenaBrowserAction
    from liveweb_arena.core.models import BrowserObservation as ArenaBrowserObservation
    from liveweb_arena.core.models import TrajectoryStep as ArenaTrajectoryStep

    action = None
    if event.action is not None:
        action = ArenaBrowserAction(action_type=event.action.action_type, params=dict(event.action.params))
    observation = ArenaBrowserObservation(
        url=event.observation.url,
        title=event.observation.title,
        accessibility_tree=event.observation.accessibility_tree,
    )
    return ArenaTrajectoryStep(
        step_num=event.step_num,
        observation=observation,
        action=action,
        action_result=event.action_result,
        prompt=event.prompt,
        raw_response=event.raw_response,
    )


def _fallback_system_prompt(task: TeacherTaskSpec) -> str:
    return (
        "You are a web automation agent that interacts with real websites to complete tasks.\n\n"
        "You have access to a browser and can navigate to any website to gather information.\n"
        "Use the provided tools to interact with the browser.\n\n"
        f"{task.combined_intent}\n\n"
        "## Tips\n\n"
        "- First analyze the task and decide which website to visit\n"
        "- Use the goto tool to navigate to the appropriate URL\n"
        "- Homepage/list data may be inaccurate. Always visit detail pages for precise values\n"
        "- When done, use the stop tool with your answers\n"
    )


def _system_prompt(task: TeacherTaskSpec, result: SolveResult) -> str:
    stats = result.stats or {}
    prompt = stats.get("arena_system_prompt")
    if isinstance(prompt, str) and prompt.strip():
        return prompt
    return _fallback_system_prompt(task)


def normalize_system_prompt_for_slime(prompt: str) -> str:
    text = prompt
    if "## Response Rules" not in text and "## Tasks to Complete" in text:
        text = text.replace("## Tasks to Complete", SLIME_RESPONSE_RULES + "## Tasks to Complete", 1)
    if "## Tips" in text and "Only visit allowed domains" not in text:
        text = text.rstrip() + "\n" + SLIME_EXTRA_TIPS
    return text


def normalize_user_prompt_for_slime(content: str) -> str:
    if "What is your next action? Use one of the available tools." in content and SLIME_USER_TOOLCALL_SUFFIX not in content:
        return content.rstrip() + "\n" + SLIME_USER_TOOLCALL_SUFFIX
    return content


def normalize_messages_for_slime(messages: list[dict]) -> list[dict]:
    normalized: list[dict] = []
    for idx, message in enumerate(messages):
        copied = dict(message)
        if copied.get("role") == "system" and isinstance(copied.get("content"), str):
            copied["content"] = normalize_system_prompt_for_slime(copied["content"])
        elif copied.get("role") == "user" and isinstance(copied.get("content"), str):
            copied["content"] = normalize_user_prompt_for_slime(copied["content"])
        normalized.append(copied)
    return normalized


def solve_result_to_sft_record(task: TeacherTaskSpec, result: SolveResult, config: TeacherConfig | None = None) -> dict:
    cfg = config or TeacherConfig()
    result = compact_teacher_result(task, result)
    protocol = _build_protocol()
    messages = [{"role": "system", "content": _system_prompt(task, result)}]
    for step in result.trajectory:
        messages.extend(protocol.serialize_step(_arena_trajectory_step(step)))
    if result.final_answer:
        cfg2 = TeacherConfig()
        ensure_arena_on_path(cfg2)
        from liveweb_arena.core.models import BrowserAction as ArenaBrowserAction
        from liveweb_arena.core.models import BrowserObservation, TrajectoryStep

        last_obs = result.trajectory[-1].observation if result.trajectory else None
        stop_observation = BrowserObservation(
            url="" if last_obs is None else last_obs.url,
            title="" if last_obs is None else last_obs.title,
            accessibility_tree="" if last_obs is None else last_obs.accessibility_tree,
        )
        stop_step = TrajectoryStep(
            step_num=len(result.trajectory),
            observation=stop_observation,
            action=ArenaBrowserAction(action_type="stop", params={"final": {"answers": dict(result.final_answer)}}),
            action_result="Success",
            prompt=None,
        )
        messages.extend(protocol.serialize_step(stop_step))
    messages = normalize_messages_for_slime(messages)
    return {
        "task_id": task.task_id,
        "seed": task.seed,
        "messages": messages,
        "tools": protocol.get_tools(),
        "success": result.success,
        "score": None if result.validation_summary is None else result.validation_summary.score,
        "teacher_source": cfg.teacher_source,
        "solver_version": cfg.solver_version,
        "prompt_serialization_mode": "arena_protocol_slime_sft",
    }


def is_trainable_teacher_result(result: SolveResult, min_score: float = 1.0) -> bool:
    if result.validation_summary is None:
        return False
    return bool(result.validation_summary.success and float(result.validation_summary.score) >= float(min_score))


def load_online_trainable_templates(path: str | Path | None = None) -> set[str]:
    candidate = Path(
        path
        or os.environ.get("TEACHER_ONLINE_COVERAGE_PATH")
        or (TeacherConfig().package_root / "docs" / "online_teacher_coverage.json")
    )
    if not candidate.exists():
        return set()
    payload = json.loads(candidate.read_text(encoding="utf-8"))
    items = payload.get("trainable_templates", [])
    return {str(item) for item in items}


def is_online_export_allowed(
    task: TeacherTaskSpec,
    result: SolveResult,
    coverage_path: str | Path | None = None,
    min_score: float = 1.0,
) -> bool:
    if not is_trainable_teacher_result(result, min_score=min_score):
        return False
    allowed = load_online_trainable_templates(coverage_path)
    if not allowed:
        return True
    template_names = {subtask.template_name for subtask in task.subtasks}
    return template_names.issubset(allowed)


def export_sft_jsonl(path: str | Path, task: TeacherTaskSpec, result: SolveResult, config: TeacherConfig | None = None) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    if not is_online_export_allowed(task, result):
        return target
    with target.open("a", encoding="utf-8") as f:
        f.write(json.dumps(solve_result_to_sft_record(task, result, config), ensure_ascii=False) + "\n")
    return target
