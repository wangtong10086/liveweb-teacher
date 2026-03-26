#!/usr/bin/env python3
"""Rewrite exported teacher data without wait actions while preserving stop/final answers."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from teacher.bridge import TaskRegistryBridge
from teacher.core import TeacherConfig
from teacher.core.types import BrowserAction, Observation, SolveResult, TeacherTaskSpec, TrajectoryEvent, ValidationSummary
from teacher.exporter import export_sft_jsonl, export_trajectory_jsonl


def _load_task_spec(task_id: int, seed: int, bridge: TaskRegistryBridge) -> TeacherTaskSpec:
    import asyncio

    return asyncio.run(bridge.build_task_spec(task_id, seed=seed))


def _extract_final_answer_from_sft_record(record: dict) -> dict:
    for message in reversed(record.get("messages", [])):
        for tool_call in message.get("tool_calls", []):
            fn = tool_call.get("function", {})
            if fn.get("name") != "stop":
                continue
            args = json.loads(fn.get("arguments", "{}"))
            answers = args.get("answers", {})
            if isinstance(answers, dict):
                return dict(answers)
    return {}


def _solve_result_from_rows(traj_row: dict, sft_row: dict | None = None) -> SolveResult:
    validation = traj_row.get("validation_summary")
    validation_summary = None
    if validation is not None:
        validation_summary = ValidationSummary(
            score=float(validation["score"]),
            success=bool(validation["success"]),
            answer_details=list(validation.get("answer_details", [])),
            failure_reason=validation.get("failure_reason"),
            metadata=dict(validation.get("metadata", {})),
        )
    trajectory = []
    for item in traj_row.get("trajectory", []):
        action = item.get("action")
        trajectory.append(
            TrajectoryEvent(
                step_num=int(item["step_num"]),
                action=None if action is None else BrowserAction(action_type=action["action_type"], params=dict(action.get("params", {}))),
                observation=Observation(
                    url=item["observation"]["url"],
                    title=item["observation"]["title"],
                    accessibility_tree=item["observation"]["accessibility_tree"],
                    raw=dict(item["observation"].get("raw", {})),
                ),
                action_result=item["action_result"],
                prompt=item.get("prompt"),
                raw_response=item.get("raw_response"),
            )
        )
    final_answer = dict(traj_row.get("final_answer", {}) or {})
    if not final_answer and sft_row is not None:
        final_answer = _extract_final_answer_from_sft_record(sft_row)
    return SolveResult(
        success=bool(traj_row["success"]),
        final_answer=final_answer,
        trajectory=trajectory,
        evidence_urls=list(traj_row.get("evidence_urls", [])),
        stats=dict(traj_row.get("stats", {})),
        failure_reason=traj_row.get("failure_reason"),
        validation_summary=validation_summary,
        plan=None,
    )


def _load_jsonl_map(path: Path) -> dict[tuple[int, int], dict]:
    payload: dict[tuple[int, int], dict] = {}
    if not path.exists():
        return payload
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        row = json.loads(line)
        payload[(int(row["task_id"]), int(row["seed"]))] = row
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    args = parser.parse_args()

    run_dir = Path(args.run_dir)
    traj_path = run_dir / "teacher_trajectories.jsonl"
    sft_path = run_dir / "teacher_sft.jsonl"
    traj_backup = run_dir / "teacher_trajectories.with_wait.bak.jsonl"
    sft_backup = run_dir / "teacher_sft.with_wait.bak.jsonl"
    bridge = TaskRegistryBridge(TeacherConfig())

    current_traj = _load_jsonl_map(traj_path)
    current_sft = _load_jsonl_map(sft_path)
    backup_traj = _load_jsonl_map(traj_backup) if traj_backup.exists() else {}
    backup_sft = _load_jsonl_map(sft_backup) if sft_backup.exists() else {}

    merged_traj = dict(current_traj)
    for key, row in backup_traj.items():
        merged_traj[key] = row
    merged_sft = dict(current_sft)
    for key, row in backup_sft.items():
        merged_sft[key] = row

    if not traj_backup.exists() and traj_path.exists():
        traj_path.rename(traj_backup)
    if not sft_backup.exists() and sft_path.exists():
        sft_path.rename(sft_backup)

    if traj_path.exists():
        traj_path.unlink()
    if sft_path.exists():
        sft_path.unlink()

    ordered_keys = []
    seen = set()
    for source in (backup_traj, current_traj):
        for key in source.keys():
            if key not in seen:
                seen.add(key)
                ordered_keys.append(key)

    for key in ordered_keys:
        traj_row = merged_traj.get(key)
        if traj_row is None:
            continue
        sft_row = merged_sft.get(key)
        task = _load_task_spec(key[0], key[1], bridge)
        result = _solve_result_from_rows(traj_row, sft_row=sft_row)
        export_trajectory_jsonl(traj_path, task, result)
        export_sft_jsonl(sft_path, task, result)

    print(json.dumps({"run_dir": str(run_dir), "rewritten": len(ordered_keys)}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
