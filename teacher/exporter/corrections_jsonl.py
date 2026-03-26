"""Export correction-style records."""

from __future__ import annotations

import json
from pathlib import Path

from teacher.core.config import TeacherConfig
from teacher.core.types import SolveResult, TeacherTaskSpec
from teacher.exporter.compaction import compact_teacher_result
from teacher.exporter.sft_jsonl import is_online_export_allowed


def export_correction_jsonl(
    path: str | Path,
    task: TeacherTaskSpec,
    bad_result: SolveResult,
    teacher_result: SolveResult,
    config: TeacherConfig | None = None,
) -> Path:
    cfg = config or TeacherConfig()
    if not is_online_export_allowed(task, teacher_result):
        raise ValueError("teacher_result must be a strict-success teacher trajectory before correction export")
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "task_id": task.task_id,
        "templates": task.templates,
        "bad_result": bad_result.to_dict(),
        "teacher_result": compact_teacher_result(task, teacher_result).to_dict(),
        "teacher_source": cfg.teacher_source,
        "solver_version": cfg.solver_version,
    }
    with target.open("a", encoding="utf-8") as f:
        f.write(json.dumps(record, ensure_ascii=False) + "\n")
    return target
