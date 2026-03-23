"""Programmatic Taostats solver."""

from __future__ import annotations

from teacher.core.types import SolveContext, SolvePlan
from teacher.solvers.base import GenericStartUrlCanonicalSolver
from teacher.solvers.common import make_plan


def taostats_subnet_url(subnet_id: int | str) -> str:
    return f"https://taostats.io/subnets/{subnet_id}"


class TaostatsTemplateSolver(GenericStartUrlCanonicalSolver):
    def __init__(self) -> None:
        super().__init__("taostats", "taostats", wait_ms=1000)

    async def plan(self, ctx: SolveContext) -> SolvePlan:
        info = ctx.subtask.validation_info
        template = ctx.subtask.template_name
        urls: list[str] = []
        asset_keys: list[str] = []
        page_kind = "list"
        template_hints: dict[str, object] = {"plugin": "taostats", "guard": "challenge-aware"}

        if template == "taostats_subnet_info":
            subnet_id = info.get("subnet_id")
            if subnet_id is not None:
                urls = ["https://taostats.io/subnets", taostats_subnet_url(subnet_id)]
                asset_keys = [str(subnet_id)]
                page_kind = "detail"
                template_hints["required_subnet_ids"] = [str(subnet_id)]
        elif template == "taostats_comparison":
            subnet1 = info.get("subnet1_id")
            subnet2 = info.get("subnet2_id")
            urls = ["https://taostats.io/subnets"]
            if subnet1 is not None:
                urls.append(taostats_subnet_url(subnet1))
                asset_keys.append(str(subnet1))
            if subnet2 is not None:
                urls.append(taostats_subnet_url(subnet2))
                asset_keys.append(str(subnet2))
            page_kind = "list_and_detail"
            template_hints["required_subnet_ids"] = list(asset_keys)
        elif template == "taostats_analysis":
            subnet_ids = [str(item) for item in info.get("subnet_ids", []) if item is not None]
            urls = ["https://taostats.io/subnets"]
            urls.extend(taostats_subnet_url(item) for item in subnet_ids[:3])
            asset_keys.extend(subnet_ids[:3])
            page_kind = "list_and_detail"
            template_hints["required_subnet_ids"] = list(asset_keys)
        elif template in {
            "taostats_ranking",
            "taostats_price_change",
            "taostats_threshold",
            "taostats_multi_condition",
            "taostats_delta",
            "taostats_range_count",
            "taostats_percentage",
        }:
            urls = ["https://taostats.io/subnets"]
            template_hints["required_subnet_ids"] = [str(item) for item in info.get("subnet_ids", []) if item is not None]

        if not urls:
            urls = [ctx.subtask.start_url]

        return make_plan(
            solver_name=self.__class__.__name__,
            plugin_name="taostats",
            template_name=template,
            urls=urls,
            subtask=ctx.subtask,
            stop_condition="Stop after collecting the Taostats subnet list or detail pages required for this template.",
            wait_ms=self.wait_ms,
            page_kind=page_kind,
            asset_keys=asset_keys,
            fallback_urls=[ctx.subtask.start_url],
            template_hints=template_hints,
        )
