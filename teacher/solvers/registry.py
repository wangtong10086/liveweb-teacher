"""Registry for template solver lookup."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict

from teacher.core.types import TeacherSubTaskSpec

from .base import GenericStartUrlCanonicalSolver
from .arxiv import ArxivTemplateSolver
from .coingecko import CoinGeckoTemplateSolver
from .hackernews import HackerNewsTemplateSolver
from .hybrid import HybridTemplateSolver
from .openmeteo import OpenMeteoTemplateSolver
from .stooq import StooqTemplateSolver
from .taostats import TaostatsTemplateSolver


WAIT_BY_PLUGIN = {
    "taostats": 1000,
    "hackernews": 250,
    "openmeteo": 0,
    "arxiv": 250,
    "stooq": 250,
    "coingecko": 500,
    "hybrid": 500,
}


@dataclass
class SolverRegistry:
    solvers: Dict[str, Any]

    def get_solver(self, subtask: TeacherSubTaskSpec) -> Any:
        solver = self.solvers.get(subtask.template_name)
        if solver is None:
            wait_ms = WAIT_BY_PLUGIN.get(subtask.plugin_name, 0)
            solver = GenericStartUrlCanonicalSolver(subtask.plugin_name, subtask.template_name, wait_ms=wait_ms)
        return solver


def build_default_registry() -> SolverRegistry:
    template_specs = {
        "stooq": [
            "stooq_price",
            "stooq_comparison",
            "stooq_ranking",
            "stooq_sector_analysis",
            "stooq_currency",
            "stooq_volatility",
            "stooq_range_position",
        ],
        "coingecko": [
            "coingecko_price",
            "coingecko_volume",
            "coingecko_comparison",
            "coingecko_rank",
            "coingecko_top_movers",
            "coingecko_supply",
            "coingecko_ath",
            "coingecko_performance",
        ],
        "hackernews": [
            "hackernews_multi_condition_filter",
            "hackernews_extrema_comparison",
            "hackernews_category_comparison",
            "hackernews_news_summary",
        ],
        "openmeteo": [
            "openmeteo_current",
            "openmeteo_comparison",
            "openmeteo_hourly_extrema",
            "openmeteo_forecast_trend",
        ],
        "arxiv": [
            "arxiv_paper_info",
            "arxiv_author_extrema",
            "arxiv_category_comparison",
            "arxiv_multi_author_filter",
            "arxiv_title_length_extrema",
        ],
        "taostats": [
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
        ],
        "hybrid": [
            "hybrid_top_performer",
            "hybrid_ranking",
            "hybrid_conditional_branch",
            "hybrid_anomaly_detection",
            "hybrid_chained_decision",
            "hybrid_cross_domain_calc",
            "hybrid_portfolio_rebalance",
            "hybrid_satisficing_search",
        ],
    }
    plugin_solver_builders = {
        "stooq": StooqTemplateSolver,
        "coingecko": CoinGeckoTemplateSolver,
        "hackernews": HackerNewsTemplateSolver,
        "openmeteo": OpenMeteoTemplateSolver,
        "arxiv": ArxivTemplateSolver,
        "taostats": TaostatsTemplateSolver,
        "hybrid": HybridTemplateSolver,
    }
    solvers: Dict[str, Any] = {}
    for plugin_name, template_names in template_specs.items():
        for template_name in template_names:
            solver = plugin_solver_builders[plugin_name]()
            solver.plugin_name = plugin_name
            solver.template_name = template_name
            solvers[template_name] = solver
    return SolverRegistry(solvers=solvers)
