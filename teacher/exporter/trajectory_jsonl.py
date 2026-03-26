"""Export teacher trajectories to JSONL."""

from __future__ import annotations

import json
from pathlib import Path

from teacher.core.config import TeacherConfig
from teacher.core.types import SolveResult, TeacherTaskSpec
from teacher.exporter.compaction import compact_teacher_result


def trajectory_record(task: TeacherTaskSpec, result: SolveResult, config: TeacherConfig | None = None) -> dict:
    cfg = config or TeacherConfig()
    result = compact_teacher_result(task, result)
    return {
        "task_id": task.task_id,
        "seed": task.seed,
        "templates": task.templates,
        "num_subtasks": task.num_subtasks,
        "success": result.success,
        "score": None if result.validation_summary is None else result.validation_summary.score,
        "final_answer": dict(result.final_answer),
        "trajectory_steps": len(result.trajectory),
        "evidence_urls": list(result.evidence_urls),
        "failure_reason": result.failure_reason,
        "validation_summary": None if result.validation_summary is None else result.validation_summary.to_dict(),
        "trajectory": [item.to_dict() for item in result.trajectory],
        "teacher_source": cfg.teacher_source,
        "solver_version": cfg.solver_version,
    }


def export_trajectory_jsonl(path: str | Path, task: TeacherTaskSpec, result: SolveResult, config: TeacherConfig | None = None) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("a", encoding="utf-8") as f:
        f.write(json.dumps(trajectory_record(task, result, config), ensure_ascii=False) + "\n")
    return target
