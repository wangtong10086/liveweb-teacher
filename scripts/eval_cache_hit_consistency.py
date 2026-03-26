#!/usr/bin/env python3
"""Run cache-hit replay vs legacy runtime consistency checks."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from teacher.bridge import TaskRegistryBridge
from teacher.core import TeacherConfig
from teacher.core.types import SolveContext, TaskJob
from teacher.dataset_generation import is_cache_hit_replay_compatible, route_mode_for_urls
from teacher.planner import DomainAwareCompositePlanner
from teacher.runtime import CacheReplayExecutor, LiveWebArenaAdapter, compare_cache_hit_results
from teacher.solvers import build_default_registry


def _load_suite_rows(coverage_path: Path, compatible_templates: set[str]) -> list[dict]:
    payload = json.loads(coverage_path.read_text(encoding="utf-8"))
    template_summary = payload.get("template_summary", {})
    rows: list[dict] = []
    for template_name in sorted(compatible_templates):
        summary = template_summary.get(template_name, {})
        success_rows = [
            row for row in summary.get("rows", [])
            if row.get("success") is True and float(row.get("score", 0.0)) >= 1.0
        ][:3]
        for row in success_rows:
            rows.append(
                {
                    "template_name": template_name,
                    "task_id": int(row["task_id"]),
                    "seed": int(row["seed"]),
                }
            )
    return rows


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--coverage", default="/home/xmyf/liveweb-teacher/docs/online_teacher_coverage.json")
    parser.add_argument("--output", default="/home/xmyf/liveweb-teacher/docs/cache_hit_consistency_report.json")
    args = parser.parse_args()

    config = TeacherConfig()
    bridge = TaskRegistryBridge(config)
    registry = build_default_registry()
    planner = DomainAwareCompositePlanner()
    replay = CacheReplayExecutor(config)
    compatible_templates = set(config.cache_hit_compatible_templates)
    allowed_actions = set(config.cache_hit_replay_allowed_actions)
    rows = _load_suite_rows(Path(args.coverage), compatible_templates)

    report_rows: list[dict] = []
    diff_taxonomy: Counter[str] = Counter()
    by_template: dict[str, dict[str, int]] = defaultdict(lambda: {"checked": 0, "passed": 0, "failed": 0})

    for row in rows:
        task_id = row["task_id"]
        seed = row["seed"]
        task_spec = await bridge.build_task_spec(task_id, seed=seed)
        subplans = []
        for subtask in task_spec.subtasks:
            solver = registry.get_solver(subtask)
            subplans.append(await solver.plan(SolveContext(task_spec=task_spec, subtask=subtask)))
        composite = await planner.build_plan(task_spec, subplans)
        mode, _ = route_mode_for_urls(
            [str(action.action.params.get("url", "")).strip() for action in composite.actions if action.action.action_type == "goto"],
            replay.cache_manager.get_cached,
        )
        compatible, reason = is_cache_hit_replay_compatible(
            type(
                "_Tmp",
                (),
                {
                    "task_spec": task_spec,
                    "plan": composite,
                },
            )(),
            compatible_templates=compatible_templates,
            allowed_actions=allowed_actions,
        )
        if mode != "cache_hit" or not compatible:
            report_rows.append(
                {
                    "task_id": task_id,
                    "seed": seed,
                    "template_name": row["template_name"],
                    "status": "skipped",
                    "reason": reason or mode,
                }
            )
            continue

        fast_result = await replay.execute_prepared_task(task_spec, composite)
        slow_adapter = LiveWebArenaAdapter(config)
        try:
            slow_result = await slow_adapter.execute_prepared_task(
                task_spec,
                composite,
                strict_cache_only=True,
                cache_manager=replay.cache_manager,
            )
        finally:
            await slow_adapter.close()

        comparison = compare_cache_hit_results(task_spec, fast_result, slow_result)
        by_template[row["template_name"]]["checked"] += 1
        if comparison["consistent"]:
            by_template[row["template_name"]]["passed"] += 1
        else:
            by_template[row["template_name"]]["failed"] += 1
            for key, count in comparison["diff_taxonomy"].items():
                diff_taxonomy[key] += int(count)
        report_rows.append(
            {
                "task_id": task_id,
                "seed": seed,
                "template_name": row["template_name"],
                "status": "checked",
                "consistent": comparison["consistent"],
                "diff_taxonomy": comparison["diff_taxonomy"],
                "diffs": comparison["diffs"],
            }
        )

    report = {
        "sample_count": len(rows),
        "checked": sum(item["checked"] for item in by_template.values()),
        "passed": sum(item["passed"] for item in by_template.values()),
        "failed": sum(item["failed"] for item in by_template.values()),
        "template_coverage": dict(by_template),
        "diff_taxonomy": dict(diff_taxonomy),
        "rows": report_rows,
    }
    Path(args.output).write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
