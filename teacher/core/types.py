"""Environment-agnostic data structures."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class TeacherSubTaskSpec:
    plugin_name: str
    template_name: str
    intent: str
    answer_tag: str
    start_url: str
    validation_info: Dict[str, Any]
    expected_steps: int = 5
    required_domains: List[str] = field(default_factory=list)
    target_assets: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TeacherTaskSpec:
    task_id: Optional[int]
    seed: int
    templates: List[tuple[str, str]]
    subtasks: List[TeacherSubTaskSpec]
    combined_intent: str
    required_domains: List[str]
    target_assets: List[str]
    num_subtasks: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class BrowserAction:
    action_type: str
    params: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PlannedAction:
    action: BrowserAction
    reason: str = ""
    subtask_template: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "action": self.action.to_dict(),
            "reason": self.reason,
            "subtask_template": self.subtask_template,
        }


@dataclass
class SolvePlan:
    solver_name: str
    plugin_name: str
    template_name: str
    actions: List[PlannedAction]
    stop_condition: str
    fallback: List[PlannedAction] = field(default_factory=list)
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "solver_name": self.solver_name,
            "plugin_name": self.plugin_name,
            "template_name": self.template_name,
            "actions": [item.to_dict() for item in self.actions],
            "stop_condition": self.stop_condition,
            "fallback": [item.to_dict() for item in self.fallback],
            "metadata": self.metadata,
        }


@dataclass
class CompositePlan:
    task_id: Optional[int]
    subplans: List[SolvePlan]
    actions: List[PlannedAction]
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "task_id": self.task_id,
            "subplans": [item.to_dict() for item in self.subplans],
            "actions": [item.to_dict() for item in self.actions],
            "metadata": self.metadata,
        }


@dataclass
class Observation:
    url: str
    title: str
    accessibility_tree: str
    raw: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class TrajectoryEvent:
    step_num: int
    action: Optional[BrowserAction]
    observation: Observation
    action_result: str
    prompt: Optional[str] = None
    raw_response: Optional[str] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "step_num": self.step_num,
            "action": None if self.action is None else self.action.to_dict(),
            "observation": self.observation.to_dict(),
            "action_result": self.action_result,
            "prompt": self.prompt,
            "raw_response": self.raw_response,
        }


@dataclass
class ValidationSummary:
    score: float
    success: bool
    answer_details: List[Dict[str, Any]] = field(default_factory=list)
    failure_reason: Optional[str] = None
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class SolveResult:
    success: bool
    final_answer: Dict[str, Any]
    trajectory: List[TrajectoryEvent]
    evidence_urls: List[str]
    stats: Dict[str, Any] = field(default_factory=dict)
    failure_reason: Optional[str] = None
    validation_summary: Optional[ValidationSummary] = None
    plan: Optional[CompositePlan] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "success": self.success,
            "final_answer": self.final_answer,
            "trajectory": [item.to_dict() for item in self.trajectory],
            "evidence_urls": list(self.evidence_urls),
            "stats": dict(self.stats),
            "failure_reason": self.failure_reason,
            "validation_summary": None if self.validation_summary is None else self.validation_summary.to_dict(),
            "plan": None if self.plan is None else self.plan.to_dict(),
        }


@dataclass
class SolveContext:
    task_spec: TeacherTaskSpec
    subtask: TeacherSubTaskSpec
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass
class TaskJob:
    job_id: str
    task_id: int
    bucket: str
    combo_templates: List[str]
    retry_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class PlannedTaskJob:
    job: TaskJob
    task_spec: TeacherTaskSpec
    plan: CompositePlan
    planned_urls: List[str]
    required_plugins: List[str]
    predicted_mode: str
    cold_urls: List[str] = field(default_factory=list)
    waiting_urls: List[str] = field(default_factory=list)
    claimed_urls: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "job": self.job.to_dict(),
            "task_spec": self.task_spec.to_dict(),
            "plan": self.plan.to_dict(),
            "planned_urls": list(self.planned_urls),
            "required_plugins": list(self.required_plugins),
            "predicted_mode": self.predicted_mode,
            "cold_urls": list(self.cold_urls),
            "waiting_urls": list(self.waiting_urls),
            "claimed_urls": list(self.claimed_urls),
        }


@dataclass
class RuntimeLease:
    lease_id: str
    mode: str
    plugin_group: Optional[str] = None
    restart_count: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)


@dataclass
class RuntimePoolStats:
    pool_name: str
    capacity: int
    running: int
    queued: int

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)
