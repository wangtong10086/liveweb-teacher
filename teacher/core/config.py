"""Configuration for liveweb-teacher."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os


def _parse_csv_env(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    raw = os.environ.get(name, "")
    if not raw.strip():
        return default
    return tuple(item.strip() for item in raw.split(",") if item.strip())


@dataclass(frozen=True)
class TeacherConfig:
    """Top-level project config."""

    arena_path: Path = Path(os.environ.get("LIVEWEB_ARENA_PATH", "/home/xmyf/liveweb-arena"))
    task_registry_version: str = os.environ.get("TASK_REGISTRY_VERSION", "v2")
    use_cache_mode: bool = True
    max_recent_steps_for_canonical_plan: int = 2
    teacher_source: str = "rule_based"
    solver_version: str = "v1"
    stooq_browser_direct: bool = os.environ.get("LIVEWEB_TEACHER_STOOQ_DIRECT", "1").lower() not in {
        "0",
        "false",
        "no",
    }
    stooq_page_fallback: bool = os.environ.get("LIVEWEB_TEACHER_STOOQ_PAGE_FALLBACK", "1").lower() not in {
        "0",
        "false",
        "no",
    }
    cache_hit_execution_mode: str = os.environ.get("LIVEWEB_TEACHER_CACHE_HIT_EXECUTION_MODE", "replay_only").strip().lower()
    cache_hit_compatible_templates_env: tuple[str, ...] = _parse_csv_env(
        "LIVEWEB_TEACHER_CACHE_HIT_COMPATIBLE_TEMPLATES",
        (
            "coingecko_price",
            "coingecko_comparison",
            "hackernews_news_summary",
            "hackernews_category_comparison",
            "taostats_subnet_info",
            "stooq_currency",
        ),
    )
    cache_hit_replay_allowed_actions: tuple[str, ...] = ("goto", "wait", "stop")

    @property
    def package_root(self) -> Path:
        return Path(__file__).resolve().parents[2]

    @property
    def cache_hit_compatible_templates(self) -> set[str]:
        return {item for item in self.cache_hit_compatible_templates_env if item}
