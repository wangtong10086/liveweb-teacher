"""Programmatic CoinGecko solver."""

from __future__ import annotations

from teacher.core.types import SolveContext, SolvePlan
from teacher.solvers.base import GenericStartUrlCanonicalSolver
from teacher.solvers.common import make_plan


def coingecko_coin_url(coin_id: str) -> str:
    return f"https://www.coingecko.com/en/coins/{coin_id}"


class CoinGeckoTemplateSolver(GenericStartUrlCanonicalSolver):
    def __init__(self) -> None:
        super().__init__("coingecko", "coingecko", wait_ms=500)

    async def plan(self, ctx: SolveContext) -> SolvePlan:
        info = ctx.subtask.validation_info
        template = ctx.subtask.template_name
        urls: list[str] = []
        asset_keys: list[str] = []
        page_kind = "detail"
        template_hints: dict[str, object] = {"plugin": "coingecko"}

        if template in {
            "coingecko_price",
            "coingecko_volume",
            "coingecko_rank",
            "coingecko_supply",
            "coingecko_ath",
            "coingecko_performance",
        }:
            coin_id = str(info.get("coin_id", "")).lower()
            if coin_id:
                urls.append(coingecko_coin_url(coin_id))
                asset_keys.append(coin_id)
                template_hints["required_coin_ids"] = [coin_id]
        elif template == "coingecko_comparison":
            coin1 = str(info.get("coin1_id", "")).lower()
            coin2 = str(info.get("coin2_id", "")).lower()
            urls.extend(url for url in [coingecko_coin_url(coin1) if coin1 else "", coingecko_coin_url(coin2) if coin2 else ""] if url)
            asset_keys.extend(key for key in [coin1, coin2] if key)
            page_kind = "detail_set"
            template_hints["required_coin_ids"] = [key for key in [coin1, coin2] if key]
            template_hints["shared_asset_keys"] = [key for key in [coin1, coin2] if key]
        elif template == "coingecko_top_movers":
            urls.append("https://www.coingecko.com/")
            page_kind = "list"
            template_hints["list_metric"] = str(info.get("metric_field", ""))

        if not urls:
            urls = [ctx.subtask.start_url]

        return make_plan(
            solver_name=self.__class__.__name__,
            plugin_name="coingecko",
            template_name=template,
            urls=urls,
            subtask=ctx.subtask,
            stop_condition="Stop after visiting the canonical CoinGecko page(s) required for this template.",
            wait_ms=self.wait_ms,
            page_kind=page_kind,
            asset_keys=asset_keys,
            fallback_urls=[ctx.subtask.start_url],
            template_hints=template_hints,
        )
