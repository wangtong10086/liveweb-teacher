"""Programmatic ArXiv solver."""

from __future__ import annotations

from teacher.core.types import SolveContext, SolvePlan
from teacher.solvers.base import GenericStartUrlCanonicalSolver
from teacher.solvers.common import make_plan


def arxiv_list_url(category_code: str) -> str:
    return f"https://arxiv.org/list/{category_code}/new"


class ArxivTemplateSolver(GenericStartUrlCanonicalSolver):
    def __init__(self) -> None:
        super().__init__("arxiv", "arxiv", wait_ms=250)

    async def plan(self, ctx: SolveContext) -> SolvePlan:
        info = ctx.subtask.validation_info
        template = ctx.subtask.template_name
        urls: list[str] = []
        page_kind = "list"
        asset_keys: list[str] = []
        template_hints: dict[str, object] = {"plugin": "arxiv"}

        if template in {
            "arxiv_paper_info",
            "arxiv_author_extrema",
            "arxiv_multi_author_filter",
            "arxiv_title_length_extrema",
        }:
            category_code = str(info.get("category_code", "")).strip()
            if category_code:
                urls.append(arxiv_list_url(category_code))
                asset_keys.append(category_code)
                template_hints["category_code"] = category_code
                template_hints["required_listing_count"] = int(info.get("rank", info.get("top_n", 1)) or 1)
        elif template == "arxiv_category_comparison":
            cat1 = str(info.get("category1_code", info.get("cat1_code", ""))).strip()
            cat2 = str(info.get("category2_code", info.get("cat2_code", ""))).strip()
            if cat1:
                urls.append(arxiv_list_url(cat1))
                asset_keys.append(cat1)
            if cat2:
                urls.append(arxiv_list_url(cat2))
                asset_keys.append(cat2)
            template_hints["comparison_categories"] = [cat for cat in [cat1, cat2] if cat]
            template_hints["required_listing_count"] = 2

        if not urls:
            urls = [ctx.subtask.start_url]

        return make_plan(
            solver_name=self.__class__.__name__,
            plugin_name="arxiv",
            template_name=template,
            urls=urls,
            subtask=ctx.subtask,
            stop_condition="Stop after visiting the canonical ArXiv listing pages required by the template.",
            wait_ms=self.wait_ms,
            page_kind=page_kind,
            asset_keys=asset_keys,
            fallback_urls=[ctx.subtask.start_url],
            template_hints=template_hints,
        )
