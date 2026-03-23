"""Lightweight self-checks for environments without pytest."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from teacher.bridge.task_registry import TaskRegistryBridge
from teacher.core.types import BrowserAction, PlannedAction, SolveContext, SolvePlan, SolveResult, TeacherSubTaskSpec, TeacherTaskSpec, ValidationSummary
from teacher.exporter.sft_jsonl import solve_result_to_sft_record
from teacher.planner import DomainAwareCompositePlanner
from teacher.solvers import CoinGeckoTemplateSolver, build_default_registry


async def _bridge_and_registry_smoke() -> None:
    bridge = TaskRegistryBridge()
    task = await bridge.build_task_spec(1)
    registry = build_default_registry()
    assert task.num_subtasks >= 1
    assert registry.get_solver(task.subtasks[0]).template_name == task.subtasks[0].template_name


async def _planner_smoke() -> None:
    task = TeacherTaskSpec(
        task_id=1,
        seed=42,
        templates=[("stooq", "stooq_price"), ("stooq", "stooq_comparison")],
        subtasks=[],
        combined_intent="test",
        required_domains=[],
        target_assets=[],
        num_subtasks=2,
    )
    a = SolvePlan(
        solver_name="A",
        plugin_name="stooq",
        template_name="stooq_price",
        actions=[PlannedAction(BrowserAction("goto", {"url": "https://stooq.com/q/?s=aapl.us"}))],
        stop_condition="done",
    )
    b = SolvePlan(
        solver_name="B",
        plugin_name="stooq",
        template_name="stooq_comparison",
        actions=[
            PlannedAction(BrowserAction("goto", {"url": "https://stooq.com/q/?s=aapl.us"})),
            PlannedAction(BrowserAction("goto", {"url": "https://stooq.com/q/?s=msft.us"})),
        ],
        stop_condition="done",
    )
    composite = await DomainAwareCompositePlanner().build_plan(task, [a, b])
    urls = [item.action.params["url"] for item in composite.actions if item.action.action_type == "goto"]
    assert urls == ["https://stooq.com/q/?s=aapl.us", "https://stooq.com/q/?s=msft.us"]


def _exporter_smoke() -> None:
    task = TeacherTaskSpec(
        task_id=123,
        seed=99,
        templates=[("stooq", "stooq_price")],
        subtasks=[],
        combined_intent="test intent",
        required_domains=[],
        target_assets=[],
        num_subtasks=1,
    )
    result = SolveResult(
        success=True,
        final_answer={"answer1": "123.45"},
        trajectory=[],
        evidence_urls=["https://stooq.com/q/?s=aapl.us"],
        validation_summary=ValidationSummary(score=1.0, success=True),
    )
    record = solve_result_to_sft_record(task, result)
    assert record["messages"][-1]["tool_calls"][0]["function"]["name"] == "stop"


async def _plan_smoke() -> None:
    bridge = TaskRegistryBridge()
    task = await bridge.build_task_spec(1)
    registry = build_default_registry()
    subplans = []
    for subtask in task.subtasks:
        subplans.append(await registry.get_solver(subtask).plan(SolveContext(task_spec=task, subtask=subtask)))
    composite = await DomainAwareCompositePlanner().build_plan(task, subplans)
    assert composite.actions


async def _plugin_solver_smoke() -> None:
    solver = CoinGeckoTemplateSolver()
    task = TeacherTaskSpec(
        task_id=170001,
        seed=42,
        templates=[("coingecko", "coingecko_comparison")],
        subtasks=[],
        combined_intent="compare",
        required_domains=[],
        target_assets=[],
        num_subtasks=1,
    )
    subtask = TeacherSubTaskSpec(
        plugin_name="coingecko",
        template_name="coingecko_comparison",
        intent="compare",
        answer_tag="answer1",
        start_url="https://www.coingecko.com/en/coins/tether",
        validation_info={"coin1_id": "tether", "coin2_id": "ethereum"},
    )
    plan = await solver.plan(SolveContext(task_spec=task, subtask=subtask))
    urls = [item.action.params["url"] for item in plan.actions if item.action.action_type == "goto"]
    assert urls == [
        "https://www.coingecko.com/en/coins/tether",
        "https://www.coingecko.com/en/coins/ethereum",
    ]


async def main() -> None:
    await _bridge_and_registry_smoke()
    await _planner_smoke()
    await _plan_smoke()
    await _plugin_solver_smoke()
    _exporter_smoke()
    print("liveweb-teacher self-checks passed")


if __name__ == "__main__":
    asyncio.run(main())
