"""Lightweight near-shortest composite planner."""

from __future__ import annotations

from collections import OrderedDict
from urllib.parse import urlparse

from teacher.core.types import CompositePlan, PlannedAction, SolvePlan, TeacherTaskSpec


class DomainAwareCompositePlanner:
    """
    Group same-domain plans together and deduplicate repeated go-to URLs.

    V1 intentionally uses stable heuristics rather than search.
    """

    async def build_plan(self, task: TeacherTaskSpec, subplans: list[SolvePlan]) -> CompositePlan:
        ordered_subplans = sorted(subplans, key=self._plan_sort_key)
        grouped: "OrderedDict[str, list[SolvePlan]]" = OrderedDict()
        for subplan in ordered_subplans:
            domain = self._first_domain(subplan) or f"{subplan.plugin_name}:{subplan.template_name}"
            grouped.setdefault(domain, []).append(subplan)

        merged_actions: list[PlannedAction] = []
        seen_goto_urls: set[str] = set()
        reused_urls: set[str] = set()
        for domain_plans in grouped.values():
            for subplan in domain_plans:
                for action in subplan.actions:
                    if action.action.action_type == "goto":
                        url = str(action.action.params.get("url", ""))
                        if url and url in seen_goto_urls:
                            reused_urls.add(url)
                            continue
                        if url:
                            seen_goto_urls.add(url)
                    merged_actions.append(action)

        return CompositePlan(
            task_id=task.task_id,
            subplans=ordered_subplans,
            actions=merged_actions,
            metadata={
                "planner": "domain_aware_v1",
                "domains": list(grouped.keys()),
                "deduped_gotos": len(seen_goto_urls),
                "reused_urls": sorted(reused_urls),
                "ordered_templates": [subplan.template_name for subplan in ordered_subplans],
            },
        )

    @staticmethod
    def _first_domain(subplan: SolvePlan) -> str:
        first_url = ""
        for candidate in subplan.actions:
            if candidate.action.action_type == "goto":
                first_url = str(candidate.action.params.get("url", ""))
                break
        return urlparse(first_url).netloc

    @staticmethod
    def _page_kind_rank(subplan: SolvePlan) -> int:
        page_kind = str(subplan.metadata.get("page_kind", "detail"))
        order = {
            "list": 0,
            "api_docs": 1,
            "list_and_detail": 2,
            "detail": 3,
            "detail_set": 4,
            "composite": 5,
        }
        return order.get(page_kind, 9)

    @classmethod
    def _plan_sort_key(cls, subplan: SolvePlan) -> tuple:
        domains = subplan.metadata.get("domains") or [cls._first_domain(subplan)]
        asset_keys = subplan.metadata.get("asset_keys") or []
        template_hints = subplan.metadata.get("template_hints") or {}
        shared_assets = template_hints.get("shared_asset_keys") or []
        return (
            domains[0] if domains else "",
            cls._page_kind_rank(subplan),
            0 if asset_keys else 1,
            0 if shared_assets else 1,
            -len(asset_keys),
            len(subplan.actions),
            subplan.template_name,
        )
