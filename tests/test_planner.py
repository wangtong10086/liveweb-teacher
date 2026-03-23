import asyncio

from teacher.core.types import BrowserAction, PlannedAction, SolvePlan, TeacherTaskSpec
from teacher.planner import DomainAwareCompositePlanner


def test_domain_planner_dedupes_repeated_gotos():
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
    plan_a = SolvePlan(
        solver_name="A",
        plugin_name="stooq",
        template_name="stooq_price",
        actions=[PlannedAction(BrowserAction("goto", {"url": "https://stooq.com/q/?s=aapl.us"}))],
        stop_condition="done",
    )
    plan_b = SolvePlan(
        solver_name="B",
        plugin_name="stooq",
        template_name="stooq_comparison",
        actions=[
            PlannedAction(BrowserAction("goto", {"url": "https://stooq.com/q/?s=aapl.us"})),
            PlannedAction(BrowserAction("goto", {"url": "https://stooq.com/q/?s=msft.us"})),
        ],
        stop_condition="done",
    )
    composite = asyncio.run(DomainAwareCompositePlanner().build_plan(task, [plan_a, plan_b]))
    urls = [item.action.params["url"] for item in composite.actions if item.action.action_type == "goto"]
    assert urls == ["https://stooq.com/q/?s=aapl.us", "https://stooq.com/q/?s=msft.us"]


def test_domain_planner_is_deterministic_and_prefers_list_pages():
    task = TeacherTaskSpec(
        task_id=2,
        seed=7,
        templates=[],
        subtasks=[],
        combined_intent="test",
        required_domains=[],
        target_assets=[],
        num_subtasks=2,
    )
    list_plan = SolvePlan(
        solver_name="List",
        plugin_name="coingecko",
        template_name="coingecko_top_movers",
        actions=[PlannedAction(BrowserAction("goto", {"url": "https://www.coingecko.com/"}))],
        stop_condition="done",
        metadata={"page_kind": "list", "domains": ["www.coingecko.com"], "asset_keys": []},
    )
    detail_plan = SolvePlan(
        solver_name="Detail",
        plugin_name="coingecko",
        template_name="coingecko_price",
        actions=[PlannedAction(BrowserAction("goto", {"url": "https://www.coingecko.com/en/coins/bitcoin"}))],
        stop_condition="done",
        metadata={"page_kind": "detail", "domains": ["www.coingecko.com"], "asset_keys": ["bitcoin"]},
    )
    planner = DomainAwareCompositePlanner()
    first = asyncio.run(planner.build_plan(task, [detail_plan, list_plan]))
    second = asyncio.run(planner.build_plan(task, [list_plan, detail_plan]))
    assert first.to_dict() == second.to_dict()
    urls = [item.action.params["url"] for item in first.actions if item.action.action_type == "goto"]
    assert urls[0] == "https://www.coingecko.com/"
