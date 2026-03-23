"""Core protocols for low-coupling architecture."""

from __future__ import annotations

from typing import Protocol

from .types import CompositePlan, Observation, SolveContext, SolvePlan, SolveResult, TeacherTaskSpec, ValidationSummary


class EnvironmentAdapter(Protocol):
    async def reset(self, task_spec: TeacherTaskSpec) -> Observation: ...
    async def step(self, action: str) -> Observation: ...
    async def close(self) -> None: ...


class TemplateSolver(Protocol):
    template_name: str
    plugin_name: str

    async def plan(self, ctx: SolveContext) -> SolvePlan: ...
    async def execute(self, ctx: SolveContext, plan: SolvePlan) -> SolveResult: ...


class CompositePlanner(Protocol):
    async def build_plan(self, task: TeacherTaskSpec, subplans: list[SolvePlan]) -> CompositePlan: ...


class ValidatorBridge(Protocol):
    async def validate(self, task: TeacherTaskSpec, solve_result: SolveResult) -> ValidationSummary: ...
