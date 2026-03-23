#!/usr/bin/env python3
"""Run strict-eval style batch evaluation for a single template."""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from collections import Counter
from pathlib import Path
from typing import Any
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from teacher.bridge import TaskRegistryBridge
from teacher.core.config import TeacherConfig
from teacher.core.online_eval_sets import ONLINE_TEMPLATE_TASK_IDS
from teacher.core.smoke_sets import REPRESENTATIVE_TASK_IDS
from teacher.core.types import SolveContext
from teacher.planner import DomainAwareCompositePlanner
from teacher.runtime import LiveWebArenaAdapter
from teacher.solvers import build_default_registry
from teacher.telemetry import summarize_result


async def _run_task(task_id: int, seed: int | None = None) -> dict[str, Any]:
    config = TeacherConfig()
    bridge = TaskRegistryBridge(config)
    task = await bridge.build_task_spec(task_id, seed=seed)
    registry = build_default_registry()
    subplans = []
    for subtask in task.subtasks:
        solver = registry.get_solver(subtask)
        subplans.append(await solver.plan(SolveContext(task_spec=task, subtask=subtask)))
    composite = await DomainAwareCompositePlanner().build_plan(task, subplans)
    adapter = LiveWebArenaAdapter(config)
    start = time.time()
    result = await adapter.execute_plan(task, composite)
    elapsed = time.time() - start
    summary = summarize_result(result)
    return {
        "task_id": task_id,
        "seed": task.seed,
        "template": task.subtasks[0].template_name if task.subtasks else None,
        "score": result.validation_summary.score if result.validation_summary else 0.0,
        "success": bool(result.validation_summary.success) if result.validation_summary else False,
        "steps": len(result.trajectory),
        "wall_time": elapsed,
        "failure_reason": result.failure_reason,
        "summary": summary,
        "result": result.to_dict(),
    }


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--template", required=True)
    parser.add_argument("--task-id", type=int, action="append")
    parser.add_argument("--seed", type=int, default=None)
    parser.add_argument("--task-set", choices=["representative", "online"], default="representative")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    task_id_source = REPRESENTATIVE_TASK_IDS if args.task_set == "representative" else ONLINE_TEMPLATE_TASK_IDS
    task_ids = args.task_id or task_id_source.get(args.template, [])
    if not task_ids:
        raise SystemExit(f"No task ids provided and no representative smoke set found for template {args.template!r}")

    rows = []
    for task_id in task_ids:
        rows.append(await _run_task(task_id, seed=args.seed))

    failure_taxonomy = Counter(row["failure_reason"] or "success" for row in rows)
    scores = [row["score"] for row in rows]
    steps = [row["steps"] for row in rows]
    wall_times = [row["wall_time"] for row in rows]
    payload = {
        "template": args.template,
        "count": len(rows),
        "strict_success_rate": (sum(1 for row in rows if row["success"]) / len(rows)) if rows else 0.0,
        "average_score": (sum(scores) / len(scores)) if scores else 0.0,
        "avg_steps": (sum(steps) / len(steps)) if steps else 0.0,
        "avg_wall_time": (sum(wall_times) / len(wall_times)) if wall_times else 0.0,
        "failure_taxonomy": dict(sorted(failure_taxonomy.items())),
        "rows": rows,
    }
    Path(args.output).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: payload[k] for k in ["template", "count", "strict_success_rate", "average_score", "avg_steps", "avg_wall_time", "failure_taxonomy"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
