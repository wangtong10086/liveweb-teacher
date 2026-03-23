"""Minimal CLI for liveweb-teacher."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from teacher.bridge import ArenaValidatorBridge, TaskRegistryBridge
from teacher.core.config import TeacherConfig
from teacher.core.types import SolveContext, SolveResult
from teacher.exporter import export_sft_jsonl, export_trajectory_jsonl
from teacher.exporter.sft_jsonl import load_online_trainable_templates
from teacher.planner import DomainAwareCompositePlanner
from teacher.runtime import LiveWebArenaAdapter
from teacher.solvers import build_default_registry
from teacher.telemetry import summarize_result


async def _solve_task(args: argparse.Namespace) -> int:
    config = TeacherConfig()
    bridge = TaskRegistryBridge(config)
    task = await bridge.build_task_spec(args.task_id, seed=args.seed)
    registry = build_default_registry()
    subplans = []
    for subtask in task.subtasks:
        solver = registry.get_solver(subtask)
        subplans.append(await solver.plan(SolveContext(task_spec=task, subtask=subtask)))
    composite = await DomainAwareCompositePlanner().build_plan(task, subplans)

    payload = {
        "task": task.to_dict(),
        "plan": composite.to_dict(),
    }

    if args.execute:
        adapter = LiveWebArenaAdapter(config)
        result = await adapter.execute_plan(task, composite)
        payload["result"] = result.to_dict()
        payload["summary"] = summarize_result(result)
        if args.trajectory_output:
            export_trajectory_jsonl(args.trajectory_output, task, result, config)
        if args.sft_output:
            export_sft_jsonl(args.sft_output, task, result, config)

    text = json.dumps(payload, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


async def _validate(args: argparse.Namespace) -> int:
    config = TeacherConfig()
    bridge = TaskRegistryBridge(config)
    task = await bridge.build_task_spec(args.task_id, seed=args.seed)
    validator = ArenaValidatorBridge(config)
    answers = await validator.build_oracle_answers(task)
    result = SolveResult(
        success=False,
        final_answer=answers,
        trajectory=[],
        evidence_urls=[],
    )
    summary = await validator.validate(task, result)
    text = json.dumps({"task_id": task.task_id, "answers": answers, "validation": summary.to_dict()}, ensure_ascii=False, indent=2)
    if args.output:
        Path(args.output).write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


async def _export_sft(args: argparse.Namespace) -> int:
    payload = json.loads(Path(args.input).read_text(encoding="utf-8"))
    rows = payload if isinstance(payload, list) else [payload]
    allowed_templates = load_online_trainable_templates()
    filtered = []
    for row in rows:
        summary = row.get("validation_summary") or {}
        score = float(summary.get("score", row.get("score", 0.0)) or 0.0)
        success = bool(summary.get("success", row.get("success", False)))
        row_templates = set()
        if isinstance(row.get("templates"), list):
            for item in row.get("templates", []):
                if isinstance(item, (list, tuple)) and len(item) == 2:
                    row_templates.add(str(item[1]))
                elif isinstance(item, str):
                    row_templates.add(item)
        if success and score >= 0.8 and (not allowed_templates or row_templates.issubset(allowed_templates)):
            filtered.append(row)
    Path(args.output).write_text(json.dumps(filtered, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return 0


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="liveweb-teacher")
    sub = parser.add_subparsers(dest="command", required=True)

    solve = sub.add_parser("solve-task")
    solve.add_argument("--task-id", type=int, required=True)
    solve.add_argument("--seed", type=int, default=None)
    solve.add_argument("--execute", action="store_true")
    solve.add_argument("--output")
    solve.add_argument("--trajectory-output")
    solve.add_argument("--sft-output")

    validate = sub.add_parser("validate")
    validate.add_argument("--task-id", type=int, required=True)
    validate.add_argument("--seed", type=int, default=None)
    validate.add_argument("--output")

    export = sub.add_parser("export-sft")
    export.add_argument("--input", required=True)
    export.add_argument("--output", required=True)
    return parser


def main() -> None:
    parser = _build_parser()
    args = parser.parse_args()
    if args.command == "solve-task":
        code = asyncio.run(_solve_task(args))
    elif args.command == "validate":
        code = asyncio.run(_validate(args))
    elif args.command == "export-sft":
        code = asyncio.run(_export_sft(args))
    else:  # pragma: no cover
        parser.error(f"Unknown command: {args.command}")
        return
    raise SystemExit(code)


def solve_task_main() -> None:
    parser = argparse.ArgumentParser(prog="teacher-solve-task")
    parser.add_argument("--task-id", type=int, required=True)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--output")
    parser.add_argument("--trajectory-output")
    parser.add_argument("--sft-output")
    raise SystemExit(asyncio.run(_solve_task(parser.parse_args())))


def validate_main() -> None:
    parser = argparse.ArgumentParser(prog="teacher-validate")
    parser.add_argument("--task-id", type=int, required=True)
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--output")
    raise SystemExit(asyncio.run(_validate(parser.parse_args())))


def export_sft_main() -> None:
    parser = argparse.ArgumentParser(prog="teacher-export-sft")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    raise SystemExit(asyncio.run(_export_sft(parser.parse_args())))


if __name__ == "__main__":
    main()
