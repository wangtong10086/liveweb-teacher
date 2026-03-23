"""Helpers for importing liveweb-arena lazily."""

from __future__ import annotations

import sys
from pathlib import Path

from teacher.core.config import TeacherConfig


def ensure_arena_on_path(config: TeacherConfig | None = None) -> None:
    cfg = config or TeacherConfig()
    arena_path = str(Path(cfg.arena_path).resolve())
    if arena_path not in sys.path:
        sys.path.insert(0, arena_path)
