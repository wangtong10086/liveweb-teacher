"""Runtime helpers."""

from __future__ import annotations

from teacher.core.types import Observation


def summarize_observation(raw: object) -> Observation:
    url = getattr(raw, "url", "") if raw is not None else ""
    title = getattr(raw, "title", "") if raw is not None else ""
    tree = getattr(raw, "accessibility_tree", "") if raw is not None else ""
    return Observation(url=url, title=title, accessibility_tree=tree, raw={"raw_type": type(raw).__name__})
