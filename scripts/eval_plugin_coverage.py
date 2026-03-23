#!/usr/bin/env python3
"""Evaluate solver coverage and strict-eval outcomes by plugin/template."""

from __future__ import annotations

import argparse
import asyncio
import json
from collections import defaultdict
from pathlib import Path
import sys

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from teacher.bridge import TaskRegistryBridge
from teacher.core.config import TeacherConfig


async def _task_template(task_id: int) -> tuple[str, str]:
    bridge = TaskRegistryBridge(TeacherConfig())
    task = await bridge.build_task_spec(task_id)
    subtask = task.subtasks[0]
    return subtask.plugin_name, subtask.template_name


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", action="append", required=True, help="JSON output(s) from eval_single_template_batch.py")
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    plugin_rows = defaultdict(list)
    template_rows = {}
    for item in args.input:
        payload = json.loads(Path(item).read_text(encoding="utf-8"))
        template = payload["template"]
        rows = payload.get("rows", [])
        if rows:
            plugin, _ = await _task_template(int(rows[0]["task_id"]))
        else:
            plugin = "unknown"
        plugin_rows[plugin].append(payload)
        template_rows[template] = {
            "strict_success_rate": payload["strict_success_rate"],
            "average_score": payload["average_score"],
            "avg_steps": payload["avg_steps"],
            "avg_wall_time": payload["avg_wall_time"],
            "failure_taxonomy": payload["failure_taxonomy"],
        }

    plugin_summary = {}
    trainable_templates = []
    for plugin, payloads in plugin_rows.items():
        count = sum(item["count"] for item in payloads)
        plugin_summary[plugin] = {
            "templates": sorted(item["template"] for item in payloads),
            "count": count,
            "strict_success_rate": (sum(item["strict_success_rate"] * item["count"] for item in payloads) / count) if count else 0.0,
            "average_score": (sum(item["average_score"] * item["count"] for item in payloads) / count) if count else 0.0,
        }
    for template, item in template_rows.items():
        if item["strict_success_rate"] >= 0.8:
            trainable_templates.append(template)

    payload = {
        "plugin_summary": plugin_summary,
        "template_summary": template_rows,
        "trainable_templates": sorted(trainable_templates),
    }
    Path(args.output).write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(plugin_summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
