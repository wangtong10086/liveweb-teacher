#!/usr/bin/env python3
"""Run online-aligned strict-eval coverage for liveweb-teacher."""

from __future__ import annotations

import argparse
import asyncio
import json
import time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from teacher.bridge import TaskRegistryBridge
from teacher.core import TeacherConfig
from teacher.core.online_eval_sets import (
    ONLINE_COMPOSITE_TASK_IDS,
    ONLINE_PLUGIN_FAMILIES,
    ONLINE_TEMPLATE_TASK_IDS,
    is_online_trainable_composite,
    is_online_trainable_template,
)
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
    return {
        "task_id": task_id,
        "seed": task.seed,
        "templates": [subtask.template_name for subtask in task.subtasks],
        "score": result.validation_summary.score if result.validation_summary else 0.0,
        "success": bool(result.validation_summary.success) if result.validation_summary else False,
        "steps": len(result.trajectory),
        "wall_time": elapsed,
        "failure_reason": result.failure_reason,
        "summary": summarize_result(result),
        "result": result.to_dict(),
    }


def _summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    failure_taxonomy = Counter(row["failure_reason"] or "success" for row in rows)
    scores = [float(row["score"]) for row in rows]
    steps = [int(row["steps"]) for row in rows]
    wall_times = [float(row["wall_time"]) for row in rows]
    return {
        "count": len(rows),
        "strict_success_rate": (sum(1 for row in rows if row["success"]) / len(rows)) if rows else 0.0,
        "average_score": (sum(scores) / len(scores)) if scores else 0.0,
        "avg_steps": (sum(steps) / len(steps)) if steps else 0.0,
        "avg_wall_time": (sum(wall_times) / len(wall_times)) if wall_times else 0.0,
        "failure_taxonomy": dict(sorted(failure_taxonomy.items())),
        "rows": rows,
    }


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", required=True)
    parser.add_argument("--template", action="append", help="Restrict to one or more online template names")
    parser.add_argument("--plugin", action="append", help="Restrict to one or more online plugin families")
    parser.add_argument("--skip-composites", action="store_true")
    args = parser.parse_args()

    selected_plugins = set(args.plugin or [])
    selected_templates = set(args.template or [])
    template_map = {}
    for template_name, task_ids in ONLINE_TEMPLATE_TASK_IDS.items():
        plugin_name = template_name.split("_", 1)[0]
        if selected_plugins and plugin_name not in selected_plugins:
            continue
        if selected_templates and template_name not in selected_templates:
            continue
        template_map[template_name] = task_ids

    template_summary: dict[str, Any] = {}
    plugin_rows: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for template_name, task_ids in sorted(template_map.items()):
        rows = [await _run_task(task_id) for task_id in task_ids]
        summary = _summarize_rows(rows)
        template_summary[template_name] = summary
        plugin_rows[template_name.split("_", 1)[0]].append(summary)

    composite_summary: dict[str, Any] = {}
    if not args.skip_composites:
        for item in ONLINE_COMPOSITE_TASK_IDS:
            templates = set(item["templates"])
            if selected_plugins and not any(name.split("_", 1)[0] in selected_plugins for name in templates):
                continue
            if selected_templates and not templates & selected_templates:
                continue
            rows = [await _run_task(task_id) for task_id in item["task_ids"]]
            composite_summary[item["label"]] = {
                "templates": item["templates"],
                **_summarize_rows(rows),
            }

    plugin_summary: dict[str, Any] = {}
    for plugin_name in sorted(plugin_rows):
        summaries = plugin_rows[plugin_name]
        count = sum(item["count"] for item in summaries)
        plugin_summary[plugin_name] = {
            "count": count,
            "templates": sorted(name for name in template_summary if name.startswith(f"{plugin_name}_")),
            "strict_success_rate": (sum(item["strict_success_rate"] * item["count"] for item in summaries) / count) if count else 0.0,
            "average_score": (sum(item["average_score"] * item["count"] for item in summaries) / count) if count else 0.0,
        }

    trainable_templates = sorted(
        name for name, summary in template_summary.items() if is_online_trainable_template(summary)
    )
    blocked_templates = sorted(name for name in template_summary if name not in trainable_templates)
    stable_composites = sorted(
        label for label, summary in composite_summary.items() if is_online_trainable_composite(summary)
    )

    payload = {
        "registry_version": TeacherConfig().task_registry_version,
        "online_plugin_families": sorted(ONLINE_PLUGIN_FAMILIES),
        "template_summary": template_summary,
        "plugin_summary": plugin_summary,
        "composite_summary": composite_summary,
        "trainable_templates": trainable_templates,
        "blocked_templates": blocked_templates,
        "stable_composites": stable_composites,
    }
    Path(args.output).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(
        json.dumps(
            {
                "trainable_templates": trainable_templates,
                "blocked_templates": blocked_templates,
                "stable_composites": stable_composites,
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
