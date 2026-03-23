"""Programmatic Stooq solver."""

from __future__ import annotations

from typing import Any

from teacher.core.types import SolveContext, SolvePlan
from teacher.solvers.base import GenericStartUrlCanonicalSolver
from teacher.solvers.common import make_plan


def stooq_quote_url(symbol: str) -> str:
    return f"https://stooq.com/q/?s={symbol.lower()}"


def _normalize_symbol(item: Any) -> str:
    if isinstance(item, (tuple, list)) and item:
        return str(item[0]).lower()
    return str(item).lower()


class StooqTemplateSolver(GenericStartUrlCanonicalSolver):
    def __init__(self) -> None:
        super().__init__("stooq", "stooq", wait_ms=250)

    async def plan(self, ctx: SolveContext) -> SolvePlan:
        info = ctx.subtask.validation_info
        template = ctx.subtask.template_name
        urls: list[str] = []
        asset_keys: list[str] = []
        page_kind = "detail"

        if template in {"stooq_price", "stooq_currency"}:
            symbol = str(info.get("symbol", "")).lower()
            if symbol:
                urls.append(stooq_quote_url(symbol))
                asset_keys.append(symbol)
        elif template == "stooq_comparison":
            symbols = [_normalize_symbol(s) for s in info.get("symbols", []) if s]
            urls.extend(stooq_quote_url(symbol) for symbol in symbols)
            asset_keys.extend(symbols)
        elif template == "stooq_ranking":
            instruments = [_normalize_symbol(s) for s in info.get("instruments", []) if s]
            urls.extend(stooq_quote_url(symbol) for symbol in instruments[:5])
            asset_keys.extend(instruments[:5])
            page_kind = "detail_set"
        elif template == "stooq_sector_analysis":
            group1 = [_normalize_symbol(s) for s in info.get("group1_instruments", []) if s]
            group2 = [_normalize_symbol(s) for s in info.get("group2_instruments", []) if s]
            urls.extend(stooq_quote_url(symbol) for symbol in (group1 + group2)[:6])
            asset_keys.extend((group1 + group2)[:6])
            page_kind = "detail_set"
        elif template in {"stooq_volatility", "stooq_range_position"}:
            instruments = [_normalize_symbol(s) for s in info.get("instruments", []) if s]
            if instruments:
                urls.extend(stooq_quote_url(symbol) for symbol in instruments[:4])
                asset_keys.extend(instruments[:4])
                page_kind = "detail_set"

        if not urls:
            urls = [ctx.subtask.start_url]

        return make_plan(
            solver_name=self.__class__.__name__,
            plugin_name="stooq",
            template_name=template,
            urls=urls,
            subtask=ctx.subtask,
            stop_condition="Stop after collecting the required Stooq quote pages and let validator synthesize the answer.",
            wait_ms=self.wait_ms,
            page_kind=page_kind,
            asset_keys=asset_keys,
            fallback_urls=[ctx.subtask.start_url],
            template_hints={
                "plugin": "stooq",
                "expected_symbols": asset_keys,
                "stooq_retry_prefetch_timeout": True,
                "evidence_completion": "All required Stooq quote URLs should yield collected asset data.",
            },
        )
