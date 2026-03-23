"""Shared helpers for canonical teacher solvers."""

from __future__ import annotations

from typing import Any, Iterable, Sequence
from urllib.parse import urlparse

from teacher.core.types import BrowserAction, PlannedAction, SolvePlan, TeacherSubTaskSpec


def goto_action(url: str, *, reason: str, subtask_template: str) -> PlannedAction:
    return PlannedAction(
        action=BrowserAction("goto", {"url": url}),
        reason=reason,
        subtask_template=subtask_template,
    )


def wait_action(ms: int, *, reason: str, subtask_template: str) -> PlannedAction:
    return PlannedAction(
        action=BrowserAction("wait", {"ms": ms}),
        reason=reason,
        subtask_template=subtask_template,
    )


def url_domain(url: str) -> str:
    return urlparse(url).netloc.lower()


def unique_preserve_order(items: Iterable[str]) -> list[str]:
    seen: set[str] = set()
    result: list[str] = []
    for item in items:
        if not item or item in seen:
            continue
        seen.add(item)
        result.append(item)
    return result


def make_metadata(
    *,
    urls: Sequence[str],
    page_kind: str,
    asset_keys: Sequence[str] | None = None,
    can_reuse: bool = True,
    fallback_urls: Sequence[str] | None = None,
    template_hints: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ordered_urls = unique_preserve_order(urls)
    domains = [url_domain(url) for url in ordered_urls]
    return {
        "urls": ordered_urls,
        "domains": domains,
        "page_kind": page_kind,
        "asset_keys": list(asset_keys or []),
        "can_reuse": can_reuse,
        "fallback_urls": unique_preserve_order(fallback_urls or []),
        "template_hints": dict(template_hints or {}),
    }


def make_plan(
    *,
    solver_name: str,
    plugin_name: str,
    template_name: str,
    urls: Sequence[str],
    subtask: TeacherSubTaskSpec,
    stop_condition: str,
    wait_ms: int = 0,
    wait_reason: str | None = None,
    page_kind: str = "detail",
    asset_keys: Sequence[str] | None = None,
    fallback_urls: Sequence[str] | None = None,
    template_hints: dict[str, Any] | None = None,
) -> SolvePlan:
    ordered_urls = unique_preserve_order(urls)
    actions = [
        goto_action(
            url,
            reason=f"Visit canonical teacher URL for {template_name}.",
            subtask_template=subtask.template_name,
        )
        for url in ordered_urls
    ]
    if wait_ms > 0:
        actions.append(
            wait_action(
                wait_ms,
                reason=wait_reason or "Allow the page state and GT collector to settle.",
                subtask_template=subtask.template_name,
            )
        )

    fallback = [
        goto_action(
            url,
            reason=f"Fallback URL for {template_name}.",
            subtask_template=subtask.template_name,
        )
        for url in unique_preserve_order(fallback_urls or [])
    ]

    return SolvePlan(
        solver_name=solver_name,
        plugin_name=plugin_name,
        template_name=template_name,
        actions=actions,
        stop_condition=stop_condition,
        fallback=fallback,
        metadata=make_metadata(
            urls=ordered_urls,
            page_kind=page_kind,
            asset_keys=asset_keys,
            can_reuse=True,
            fallback_urls=fallback_urls,
            template_hints=template_hints,
        ),
    )
