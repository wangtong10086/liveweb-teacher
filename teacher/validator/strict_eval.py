"""Strict-eval-oriented validation helper."""

from __future__ import annotations

from teacher.bridge.validators import ArenaValidatorBridge
from teacher.core.config import TeacherConfig
from teacher.core.types import SolveResult, TeacherTaskSpec, ValidationSummary


async def validate_with_arena(task: TeacherTaskSpec, result: SolveResult, config: TeacherConfig | None = None) -> ValidationSummary:
    bridge = ArenaValidatorBridge(config)
    return await bridge.validate(task, result)
