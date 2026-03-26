from collections import Counter

from teacher.core.types import PlannedTaskJob, TaskJob
from teacher.dataset_generation import (
    BalancedTaskStream,
    URLWarmRegistry,
    build_task_id,
    enumerate_trainable_combos,
    pick_dispatchable_network_index,
    route_mode_for_urls,
)


def test_enumerate_trainable_combos_exact_size_filters_correctly():
    combos_1 = enumerate_trainable_combos({"coingecko_price", "stooq_currency"}, 1, exact_combo_size=True)
    combos_2 = enumerate_trainable_combos({"coingecko_price", "stooq_currency"}, 2, exact_combo_size=True)
    assert any(item.template_names == ("coingecko_price",) for item in combos_1)
    assert any(item.template_names == ("stooq_currency",) for item in combos_1)
    assert any(set(item.template_names) == {"coingecko_price", "stooq_currency"} for item in combos_2)
    assert all(len(item.template_names) == 1 for item in combos_1)
    assert all(len(item.template_names) == 2 for item in combos_2)


def test_build_task_id_preserves_num_subtasks_modulo():
    task_id = build_task_id(combo_index=10, num_subtasks=3, use_index=7)
    variation_seed = (task_id - 1) % 10000
    assert (variation_seed % 4) + 1 == 3


def test_balanced_task_stream_round_robins_combos():
    combos = enumerate_trainable_combos({"coingecko_price", "stooq_currency"}, 1, exact_combo_size=True)
    stream = BalancedTaskStream(combos, 1)
    first = [stream.next()[1].template_names for _ in range(4)]
    assert first[0] != first[1]
    assert first[0] == first[2]
    assert first[1] == first[3]


def test_route_mode_for_urls_distinguishes_cache_hit_and_network_bound():
    class _Cached:
        def __init__(self, complete: bool):
            self._complete = complete

        def is_complete(self) -> bool:
            return self._complete

    pages = {
        "https://a.com/x": _Cached(True),
        "https://b.com/y": _Cached(False),
    }
    mode, cold = route_mode_for_urls(["https://a.com/x"], pages.get)
    assert mode == "cache_hit"
    assert cold == []
    mode, cold = route_mode_for_urls(["https://a.com/x", "https://b.com/y"], pages.get)
    assert mode == "network_bound"
    assert cold == ["https://b.com/y"]


def test_url_warm_registry_deduplicates_cold_urls_and_releases_waiters():
    registry = URLWarmRegistry()
    job1 = PlannedTaskJob(
        job=TaskJob(job_id="job1", task_id=1, bucket="num_task1", combo_templates=["stooq_currency"]),
        task_spec=None,  # type: ignore[arg-type]
        plan=None,  # type: ignore[arg-type]
        planned_urls=["https://stooq.com/q/?s=jpm.us"],
        required_plugins=["stooq"],
        predicted_mode="network_bound",
        cold_urls=["https://stooq.com/q/?s=jpm.us"],
    )
    claimed, waiting = registry.register(job1)
    job1.claimed_urls = claimed
    assert claimed == ["https://stooq.com/q/?s=jpm.us"]
    assert waiting == []

    job2 = PlannedTaskJob(
        job=TaskJob(job_id="job2", task_id=2, bucket="num_task1", combo_templates=["stooq_currency"]),
        task_spec=None,  # type: ignore[arg-type]
        plan=None,  # type: ignore[arg-type]
        planned_urls=["https://stooq.com/q/?s=jpm.us"],
        required_plugins=["stooq"],
        predicted_mode="network_bound",
        cold_urls=["https://stooq.com/q/?s=jpm.us"],
    )
    claimed2, waiting2 = registry.register(job2)
    job2.waiting_urls = waiting2
    assert claimed2 == []
    assert waiting2 == ["https://stooq.com/q/?s=jpm.us"]

    released = registry.complete_claims(job1, ready_urls=["https://stooq.com/q/?s=jpm.us"])
    assert [job.job.job_id for job in released] == ["job2"]


def test_pick_dispatchable_network_index_respects_plugin_limits():
    jobs = [
        PlannedTaskJob(
            job=TaskJob(job_id="a", task_id=1, bucket="num_task1", combo_templates=["stooq_currency"]),
            task_spec=None,  # type: ignore[arg-type]
            plan=None,  # type: ignore[arg-type]
            planned_urls=[],
            required_plugins=["stooq"],
            predicted_mode="network_bound",
        ),
        PlannedTaskJob(
            job=TaskJob(job_id="b", task_id=2, bucket="num_task1", combo_templates=["coingecko_price"]),
            task_spec=None,  # type: ignore[arg-type]
            plan=None,  # type: ignore[arg-type]
            planned_urls=[],
            required_plugins=["coingecko"],
            predicted_mode="network_bound",
        ),
    ]
    idx = pick_dispatchable_network_index(jobs, Counter({"stooq": 1}), {"stooq": 1, "coingecko": 2})
    assert idx == 1
