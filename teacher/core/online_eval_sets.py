"""Online-aligned regression sets for current LIVEWEB families."""

from __future__ import annotations

from typing import Dict, Iterable, List

from .smoke_sets import REPRESENTATIVE_TASK_IDS


ONLINE_PLUGIN_FAMILIES = {
    "coingecko",
    "stooq",
    "taostats",
    "hybrid",
    "hackernews",
}

ONLINE_TEMPLATE_NAMES = {
    "stooq_price",
    "stooq_comparison",
    "stooq_ranking",
    "stooq_sector_analysis",
    "stooq_currency",
    "stooq_volatility",
    "stooq_range_position",
    "coingecko_price",
    "coingecko_volume",
    "coingecko_comparison",
    "coingecko_rank",
    "coingecko_top_movers",
    "coingecko_supply",
    "coingecko_ath",
    "coingecko_performance",
    "taostats_subnet_info",
    "taostats_comparison",
    "taostats_analysis",
    "taostats_ranking",
    "taostats_price_change",
    "taostats_threshold",
    "taostats_multi_condition",
    "taostats_delta",
    "taostats_range_count",
    "taostats_percentage",
    "hackernews_multi_condition_filter",
    "hackernews_extrema_comparison",
    "hackernews_category_comparison",
    "hackernews_news_summary",
    "hybrid_top_performer",
    "hybrid_ranking",
    "hybrid_conditional_branch",
    "hybrid_portfolio_rebalance",
    "hybrid_anomaly_detection",
    "hybrid_chained_decision",
    "hybrid_satisficing_search",
}


def _seed_triplet(base_task_id: int) -> list[int]:
    # Keep the same template-combination bucket while varying the variation seed.
    return [base_task_id, base_task_id + 4, base_task_id + 8]


ONLINE_TEMPLATE_TASK_IDS: Dict[str, List[int]] = {
    template: _seed_triplet(task_ids[0])
    for template, task_ids in REPRESENTATIVE_TASK_IDS.items()
    if template in ONLINE_TEMPLATE_NAMES and task_ids
}


ONLINE_COMPOSITE_TASK_IDS = [
    {
        "label": "cg_tao_pair",
        "templates": ["taostats_subnet_info", "coingecko_price"],
        "task_ids": [2370002, 2370003, 2370004],
    },
    {
        "label": "cg_hn_pair",
        "templates": ["coingecko_price", "hackernews_news_summary"],
        "task_ids": [55630002, 55630003, 55630004],
    },
    {
        "label": "stooq_tao_pair",
        "templates": ["stooq_price", "taostats_subnet_info"],
        "task_ids": [380002, 380003, 380004],
    },
    {
        "label": "stooq_cg_pair",
        "templates": ["stooq_price", "coingecko_price"],
        "task_ids": [480002, 480003, 480004],
    },
    {
        "label": "cg_tao_hn_triplet",
        "templates": ["taostats_subnet_info", "coingecko_price", "hackernews_news_summary"],
        "task_ids": [64910002, 64910003, 64910004],
    },
    {
        "label": "cg_tao_hybrid_triplet",
        "templates": ["taostats_subnet_info", "coingecko_price", "hybrid_top_performer"],
        "task_ids": [33660002, 33660003, 33660004],
    },
    {
        "label": "cg_hn_hybrid_triplet",
        "templates": ["coingecko_price", "hybrid_ranking", "hackernews_news_summary"],
        "task_ids": [73270002, 73270003, 73270004],
    },
]


def online_template_task_ids(template_name: str) -> list[int]:
    return list(ONLINE_TEMPLATE_TASK_IDS.get(template_name, []))


def online_templates_for_plugin(plugin_name: str) -> list[str]:
    prefix = f"{plugin_name}_"
    return sorted(name for name in ONLINE_TEMPLATE_TASK_IDS if name.startswith(prefix))


def flatten_online_composite_task_ids() -> list[int]:
    ordered: list[int] = []
    seen: set[int] = set()
    for item in ONLINE_COMPOSITE_TASK_IDS:
        for task_id in item["task_ids"]:
            if task_id in seen:
                continue
            seen.add(task_id)
            ordered.append(task_id)
    return ordered


def all_online_eval_task_ids() -> list[int]:
    ordered: list[int] = []
    seen: set[int] = set()
    for task_ids in ONLINE_TEMPLATE_TASK_IDS.values():
        for task_id in task_ids:
            if task_id in seen:
                continue
            seen.add(task_id)
            ordered.append(task_id)
    for task_id in flatten_online_composite_task_ids():
        if task_id in seen:
            continue
        seen.add(task_id)
        ordered.append(task_id)
    return ordered


def is_online_trainable_template(summary: dict) -> bool:
    return (
        float(summary.get("strict_success_rate", 0.0) or 0.0) >= 0.9
        and float(summary.get("average_score", 0.0) or 0.0) >= 0.95
    )


def is_online_trainable_composite(summary: dict) -> bool:
    return (
        float(summary.get("strict_success_rate", 0.0) or 0.0) >= 0.9
        and float(summary.get("average_score", 0.0) or 0.0) >= 0.9
    )


def template_names(items: Iterable[str]) -> list[str]:
    return sorted(name for name in items if name in ONLINE_TEMPLATE_TASK_IDS)
