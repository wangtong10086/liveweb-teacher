"""Programmatic Hacker News solver."""

from __future__ import annotations

from teacher.core.types import SolveContext, SolvePlan
from teacher.solvers.base import GenericStartUrlCanonicalSolver
from teacher.solvers.common import make_plan


def hn_category_url(slug: str) -> str:
    if not slug:
        return "https://news.ycombinator.com/"
    if slug == "news":
        return "https://news.ycombinator.com/"
    return f"https://news.ycombinator.com/{slug}"


class HackerNewsTemplateSolver(GenericStartUrlCanonicalSolver):
    def __init__(self) -> None:
        super().__init__("hackernews", "hackernews", wait_ms=250)

    async def plan(self, ctx: SolveContext) -> SolvePlan:
        info = ctx.subtask.validation_info
        template = ctx.subtask.template_name
        urls: list[str] = []
        page_kind = "list"
        template_hints: dict[str, object] = {"plugin": "hackernews"}

        if template == "hackernews_category_comparison":
            cat1 = str(info.get("category1_slug", "")).lower()
            cat2 = str(info.get("category2_slug", "")).lower()
            urls = [hn_category_url(cat1), hn_category_url(cat2)]
            template_hints.update(
                {
                    "category_slugs": [slug for slug in [cat1, cat2] if slug],
                    "rank": int(info.get("rank", 1) or 1),
                    "metric_field": str(info.get("metric_field", "")),
                    "required_story_count": int(info.get("rank", 1) or 1),
                }
            )
        elif template in {
            "hackernews_multi_condition_filter",
            "hackernews_extrema_comparison",
            "hackernews_news_summary",
        }:
            urls = [ctx.subtask.start_url or "https://news.ycombinator.com/"]
            template_hints["required_story_count"] = int(info.get("story_count", 0) or 0)
            if template == "hackernews_extrema_comparison":
                template_hints["metric_field"] = str(info.get("metric_field", ""))
            if info.get("category_slug"):
                template_hints["category_slugs"] = [str(info.get("category_slug", "")).lower()]

        if not urls:
            urls = [ctx.subtask.start_url or "https://news.ycombinator.com/"]

        return make_plan(
            solver_name=self.__class__.__name__,
            plugin_name="hackernews",
            template_name=template,
            urls=urls,
            subtask=ctx.subtask,
            stop_condition="Stop after visiting the HN listing pages that expose the required story set.",
            wait_ms=self.wait_ms,
            page_kind=page_kind,
            fallback_urls=[ctx.subtask.start_url],
            template_hints=template_hints,
        )
