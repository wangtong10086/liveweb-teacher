"""Base canonical solver implementations."""

from __future__ import annotations

from teacher.core.types import BrowserAction, PlannedAction, SolveContext, SolvePlan, SolveResult


class GenericStartUrlCanonicalSolver:
    """
    Canonical shortest viable path baseline:
    visit the generated start URL, optionally wait, then stop after validation.
    """

    def __init__(self, plugin_name: str, template_name: str, wait_ms: int = 0):
        self.plugin_name = plugin_name
        self.template_name = template_name
        self.wait_ms = wait_ms

    async def plan(self, ctx: SolveContext) -> SolvePlan:
        actions = [
            PlannedAction(
                action=BrowserAction("goto", {"url": ctx.subtask.start_url}),
                reason="Visit the template start_url to trigger required GT collection.",
                subtask_template=ctx.subtask.template_name,
            )
        ]
        if self.wait_ms > 0:
            actions.append(
                PlannedAction(
                    action=BrowserAction("wait", {"ms": self.wait_ms}),
                    reason="Allow the target page to settle before final answer synthesis.",
                    subtask_template=ctx.subtask.template_name,
                )
            )
        return SolvePlan(
            solver_name=self.__class__.__name__,
            plugin_name=self.plugin_name,
            template_name=self.template_name,
            actions=actions,
            stop_condition="Stop after canonical page visit and validator-backed answer synthesis.",
            metadata={"start_url": ctx.subtask.start_url, "wait_ms": self.wait_ms},
        )

    async def execute(self, ctx: SolveContext, plan: SolvePlan) -> SolveResult:
        return SolveResult(
            success=False,
            final_answer={},
            trajectory=[],
            evidence_urls=[],
            stats={"planned_steps": len(plan.actions)},
            failure_reason="execution_not_attached",
        )
