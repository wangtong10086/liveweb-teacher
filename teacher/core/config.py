"""Configuration for liveweb-teacher."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import os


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

    @property
    def package_root(self) -> Path:
        return Path(__file__).resolve().parents[2]
