"""Programmatic Hybrid solver composed from underlying asset URLs."""

from __future__ import annotations

from teacher.core.types import SolveContext, SolvePlan
from teacher.solvers.base import GenericStartUrlCanonicalSolver
from teacher.solvers.common import make_plan
from teacher.solvers.coingecko.solver import coingecko_coin_url
from teacher.solvers.openmeteo.solver import openmeteo_docs_url
from teacher.solvers.stooq.solver import stooq_quote_url


def hybrid_asset_url(asset: dict) -> str:
    source = str(asset.get("source", "")).lower()
    if source == "coingecko":
        return coingecko_coin_url(str(asset.get("asset_id", "")).lower())
    if source == "stooq":
        symbol = str(asset.get("symbol") or asset.get("asset_id", "")).lower()
        return stooq_quote_url(symbol)
    return ""


class HybridTemplateSolver(GenericStartUrlCanonicalSolver):
    def __init__(self) -> None:
        super().__init__("hybrid", "hybrid", wait_ms=500)

    async def plan(self, ctx: SolveContext) -> SolvePlan:
        info = ctx.subtask.validation_info
        template = ctx.subtask.template_name
        urls: list[str] = []
        asset_keys: list[str] = []
        page_kind = "composite"
        template_hints: dict[str, object] = {"plugin": "hybrid", "shared_asset_keys": []}

        if template in {
            "hybrid_top_performer",
            "hybrid_ranking",
            "hybrid_portfolio_rebalance",
            "hybrid_anomaly_detection",
            "hybrid_satisficing_search",
        }:
            assets = info.get("assets", [])
            for asset in assets:
                url = hybrid_asset_url(asset)
                if url:
                    urls.append(url)
                    asset_keys.append(str(asset.get("asset_id") or asset.get("symbol") or ""))
        elif template == "hybrid_conditional_branch":
            condition_asset = info.get("condition_asset", {})
            for asset in [condition_asset, info.get("positive_target", {}), info.get("negative_target", {}), info.get("neutral_target", {})]:
                url = hybrid_asset_url(asset)
                if url:
                    urls.append(url)
                    asset_keys.append(str(asset.get("asset_id") or asset.get("symbol") or ""))
        elif template == "hybrid_chained_decision":
            level1 = info.get("level1_asset", {})
            level2 = info.get("level2_asset", {})
            targets = info.get("targets", {})
            for asset in [level1, level2, *targets.values()]:
                url = hybrid_asset_url(asset)
                if url:
                    urls.append(url)
                    asset_keys.append(str(asset.get("asset_id") or asset.get("symbol") or ""))
        elif template == "hybrid_cross_domain_calc":
            city_a = info.get("city_a", {})
            city_b = info.get("city_b", {})
            for city in [city_a, city_b]:
                query = city.get("query")
                if query:
                    # query may be a city string rather than coord_key; start_url remains safe fallback.
                    pass
            high_asset = info.get("high_diff_asset", {})
            low_asset = info.get("low_diff_asset", {})
            mid_asset = info.get("medium_asset", {})
            for asset in [high_asset, low_asset, mid_asset]:
                url = hybrid_asset_url(asset)
                if url:
                    urls.append(url)
                    asset_keys.append(str(asset.get("asset_id") or asset.get("symbol") or ""))

        if not urls:
            urls = [ctx.subtask.start_url]
        template_hints["shared_asset_keys"] = [key for key in asset_keys if key]

        return make_plan(
            solver_name=self.__class__.__name__,
            plugin_name="hybrid",
            template_name=template,
            urls=urls,
            subtask=ctx.subtask,
            stop_condition="Stop after visiting the canonical source pages needed by the hybrid template.",
            wait_ms=self.wait_ms,
            page_kind=page_kind,
            asset_keys=asset_keys,
            fallback_urls=[ctx.subtask.start_url],
            template_hints=template_hints,
        )
