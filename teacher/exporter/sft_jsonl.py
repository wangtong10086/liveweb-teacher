"""Export teacher data to SFT JSONL."""

from __future__ import annotations

import json
import os
from pathlib import Path

from teacher.core.config import TeacherConfig
from teacher.core.types import SolveResult, TeacherTaskSpec


TOOLS = [
    {"type": "function", "function": {"name": "goto", "parameters": {"type": "object"}}},
    {"type": "function", "function": {"name": "click", "parameters": {"type": "object"}}},
    {"type": "function", "function": {"name": "click_role", "parameters": {"type": "object"}}},
    {"type": "function", "function": {"name": "type", "parameters": {"type": "object"}}},
    {"type": "function", "function": {"name": "type_role", "parameters": {"type": "object"}}},
    {"type": "function", "function": {"name": "scroll", "parameters": {"type": "object"}}},
    {"type": "function", "function": {"name": "view_more", "parameters": {"type": "object"}}},
    {"type": "function", "function": {"name": "wait", "parameters": {"type": "object"}}},
    {"type": "function", "function": {"name": "stop", "parameters": {"type": "object"}}},
]


def solve_result_to_sft_record(task: TeacherTaskSpec, result: SolveResult, config: TeacherConfig | None = None) -> dict:
    cfg = config or TeacherConfig()
    messages = [
        {
            "role": "system",
            "content": "You are a browser agent. Complete the tasks and finish with stop when evidence is sufficient.",
        },
        {
            "role": "user",
            "content": task.combined_intent,
        },
    ]
    for step in result.trajectory:
        if step.action is None:
            continue
        messages.append(
            {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": f"call_{step.step_num}",
                        "type": "function",
                        "function": {
                            "name": step.action.action_type,
                            "arguments": json.dumps(step.action.params, ensure_ascii=False),
                        },
                    }
                ],
            }
        )
        messages.append(
            {
                "role": "tool",
                "tool_call_id": f"call_{step.step_num}",
                "content": step.observation.accessibility_tree[:4000],
            }
        )
    messages.append(
        {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_stop",
                    "type": "function",
                    "function": {
                        "name": "stop",
                        "arguments": json.dumps({"final": result.final_answer}, ensure_ascii=False),
                    },
                }
            ],
        }
    )
    return {
        "task_id": task.task_id,
        "seed": task.seed,
        "messages": messages,
        "tools": TOOLS,
        "success": result.success,
        "score": None if result.validation_summary is None else result.validation_summary.score,
        "teacher_source": cfg.teacher_source,
        "solver_version": cfg.solver_version,
    }


def is_trainable_teacher_result(result: SolveResult, min_score: float = 0.8) -> bool:
    if result.validation_summary is None:
        return False
    return bool(result.validation_summary.success and result.validation_summary.score >= min_score)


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
    min_score: float = 0.8,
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
