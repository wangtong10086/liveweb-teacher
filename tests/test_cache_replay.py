import asyncio

from teacher.core.config import TeacherConfig
from teacher.core.types import (
    BrowserAction,
    CompositePlan,
    Observation,
    PlannedAction,
    PlannedTaskJob,
    SolvePlan,
    SolveResult,
    TaskJob,
    TeacherSubTaskSpec,
    TeacherTaskSpec,
    TrajectoryEvent,
    ValidationSummary,
)
from teacher.dataset_generation import is_cache_hit_replay_compatible
from teacher.runtime.cache_replay import CacheReplayExecutor, compare_cache_hit_results


def _task() -> TeacherTaskSpec:
    return TeacherTaskSpec(
        task_id=123,
        seed=0,
        templates=[("coingecko", "coingecko_price")],
        subtasks=[
            TeacherSubTaskSpec(
                plugin_name="coingecko",
                template_name="coingecko_price",
                intent="price",
                answer_tag="answer1",
                start_url="https://www.coingecko.com/en/coins/bitcoin",
                validation_info={},
            )
        ],
        combined_intent="test intent",
        required_domains=[],
        target_assets=[],
        num_subtasks=1,
    )


def _result(prompt: str = "p", gt_keys: list[str] | None = None) -> SolveResult:
    return SolveResult(
        success=True,
        final_answer={"answer1": "$100"},
        trajectory=[
            TrajectoryEvent(
                step_num=0,
                action=BrowserAction("goto", {"url": "https://www.coingecko.com/en/coins/bitcoin"}),
                observation=Observation(
                    url="https://www.coingecko.com/en/coins/bitcoin",
                    title="Bitcoin",
                    accessibility_tree="Bitcoin page",
                ),
                action_result="Success",
                prompt=prompt,
            )
        ],
        evidence_urls=["https://www.coingecko.com/en/coins/bitcoin"],
        validation_summary=ValidationSummary(score=1.0, success=True),
        stats={
            "arena_system_prompt": "system prompt",
            "gt_collected_api_keys": list(gt_keys or ["bitcoin"]),
        },
    )


def test_compare_cache_hit_results_reports_identical_results_as_consistent():
    comparison = compare_cache_hit_results(_task(), _result(), _result())
    assert comparison["consistent"] is True
    assert comparison["diff_taxonomy"] == {}


def test_compare_cache_hit_results_detects_gt_key_mismatch():
    comparison = compare_cache_hit_results(_task(), _result(gt_keys=["bitcoin"]), _result(gt_keys=["ethereum"]))
    assert comparison["consistent"] is False
    assert comparison["diff_taxonomy"]["gt_collected_api_keys"] == 1


def test_cache_replay_compatibility_requires_whitelisted_templates_and_simple_actions():
    task = _task()
    plan = CompositePlan(
        task_id=task.task_id,
        subplans=[
            SolvePlan(
                solver_name="solver",
                plugin_name="coingecko",
                template_name="coingecko_price",
                actions=[],
                stop_condition="done",
            )
        ],
        actions=[
            PlannedAction(BrowserAction("goto", {"url": "https://www.coingecko.com/en/coins/bitcoin"})),
            PlannedAction(BrowserAction("wait", {"ms": 250})),
        ],
    )
    job = PlannedTaskJob(
        job=TaskJob(job_id="job1", task_id=task.task_id or 0, bucket="num_task1", combo_templates=["coingecko_price"]),
        task_spec=task,
        plan=plan,
        planned_urls=["https://www.coingecko.com/en/coins/bitcoin"],
        required_plugins=["coingecko"],
        predicted_mode="cache_hit",
    )
    ok, reason = is_cache_hit_replay_compatible(
        job,
        compatible_templates={"coingecko_price"},
        allowed_actions={"goto", "wait", "stop"},
    )
    assert ok is True
    assert reason is None

    bad_plan = CompositePlan(
        task_id=task.task_id,
        subplans=plan.subplans,
        actions=[PlannedAction(BrowserAction("click", {"selector": "#x"}))],
    )
    bad_job = PlannedTaskJob(
        job=job.job,
        task_spec=task,
        plan=bad_plan,
        planned_urls=[],
        required_plugins=["coingecko"],
        predicted_mode="cache_hit",
    )
    ok, reason = is_cache_hit_replay_compatible(
        bad_job,
        compatible_templates={"coingecko_price"},
        allowed_actions={"goto", "wait", "stop"},
    )
    assert ok is False
    assert reason == "unsupported_action:click"


def test_cached_page_to_observation_and_replay_cached_visit_use_cache_payload():
    class _CachedPage:
        html = "<html><head><title>Bitcoin | CoinGecko</title></head><body></body></html>"
        accessibility_tree = "Bitcoin page"
        api_data = {"coin_id": "bitcoin"}

    class _Collector:
        def __init__(self):
            self.calls = []

        async def on_page_visit(self, url, content, api_data=None):
            self.calls.append((url, content, api_data))

    obs = CacheReplayExecutor.cached_page_to_observation("https://www.coingecko.com/en/coins/bitcoin", _CachedPage())
    assert obs.title == "Bitcoin | CoinGecko"
    collector = _Collector()
    asyncio.run(CacheReplayExecutor.replay_cached_visit("https://www.coingecko.com/en/coins/bitcoin", _CachedPage(), collector))
    assert collector.calls == [
        ("https://www.coingecko.com/en/coins/bitcoin", "Bitcoin page", {"coin_id": "bitcoin"})
    ]


def test_cached_page_to_observation_decodes_title_entities_and_formats_tree():
    class _CachedPage:
        html = "<html><head><title>Foo &amp; Bar</title></head><body></body></html>"
        accessibility_tree = "x" * 21010
        api_data = {"coin_id": "foo"}

    obs = CacheReplayExecutor.cached_page_to_observation("https://example.com", _CachedPage())
    assert obs.title == "Foo & Bar"
    assert obs.accessibility_tree.startswith("... (content below, use view_more direction=down to see)")
    assert obs.accessibility_tree.endswith("[Page content truncated - use view_more action to see more content]")
