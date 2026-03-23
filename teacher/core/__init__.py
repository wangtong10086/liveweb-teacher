"""Core interfaces and data models."""

from .config import TeacherConfig
from .exceptions import TeacherError
from .protocols import CompositePlanner, EnvironmentAdapter, TemplateSolver, ValidatorBridge
from .types import (
    BrowserAction,
    CompositePlan,
    Observation,
    PlannedAction,
    SolveContext,
    SolvePlan,
    SolveResult,
    TeacherSubTaskSpec,
    TeacherTaskSpec,
    TrajectoryEvent,
    ValidationSummary,
)

__all__ = [
    "BrowserAction",
    "CompositePlan",
    "CompositePlanner",
    "EnvironmentAdapter",
    "Observation",
    "PlannedAction",
    "SolveContext",
    "SolvePlan",
    "SolveResult",
    "TeacherConfig",
    "TeacherError",
    "TeacherSubTaskSpec",
    "TeacherTaskSpec",
    "TemplateSolver",
    "TrajectoryEvent",
    "ValidationSummary",
    "ValidatorBridge",
]
