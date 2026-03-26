"""Bridge from task_id to environment-agnostic TeacherTaskSpec."""

from __future__ import annotations

from dataclasses import asdict
from typing import Any, Dict, List, Optional

from teacher.core.config import TeacherConfig
from teacher.core.exceptions import BridgeError
from teacher.core.types import TeacherSubTaskSpec, TeacherTaskSpec

from ._imports import ensure_arena_on_path


class TaskRegistryBridge:
    """Read-only bridge to liveweb-arena TaskRegistry and TaskManager."""

    def __init__(self, config: Optional[TeacherConfig] = None):
        self.config = config or TeacherConfig()
        ensure_arena_on_path(self.config)

        from liveweb_arena.core.task_registry import TaskRegistry
        from liveweb_arena.core.validators.base import get_template, get_registered_templates
        from liveweb_arena.core.task_manager import TaskManager
        from liveweb_arena.plugins import get_all_plugins

        self._task_registry = TaskRegistry
        self._get_template = get_template
        self._get_registered_templates = get_registered_templates
        self._task_manager = TaskManager(get_all_plugins())

    @property
    def task_manager(self):
        return self._task_manager

    def _resolve_task_config(self, task_id: int, seed: Optional[int] = None) -> dict[str, Any]:
        config = self._task_registry.parse_task_id(task_id)
        return {
            "variation_seed": config["variation_seed"] if seed is None else seed,
            "templates": list(config["templates"]),
            "num_tasks": int(config["num_tasks"]),
        }

    async def build_arena_task(
        self,
        task_id: int,
        seed: Optional[int] = None,
    ):
        """Resolve task_id into the native liveweb-arena CompositeTask."""
        task_config = self._resolve_task_config(task_id, seed=seed)
        return await self._task_manager.generate_composite_task(
            seed=task_config["variation_seed"],
            num_subtasks=task_config["num_tasks"],
            templates=task_config["templates"],
        )

    @property
    def registry_version(self) -> str:
        return self.config.task_registry_version

    def list_supported_templates(self) -> List[str]:
        """Return V1-supported template names excluding weather and openlibrary."""
        excluded_prefixes = ("weather_", "openlibrary_")
        names = []
        for name in sorted(self._get_registered_templates().keys()):
            if name.startswith(excluded_prefixes):
                continue
            names.append(name)
        return names

    async def build_task_spec(
        self,
        task_id: int,
        seed: Optional[int] = None,
    ) -> TeacherTaskSpec:
        """Resolve `task_id` into an environment-agnostic task spec."""
        task_config = self._resolve_task_config(task_id, seed=seed)
        variation_seed = int(task_config["variation_seed"])
        templates = list(task_config["templates"])
        composite = await self.build_arena_task(task_id, seed=variation_seed)

        subtasks: List[TeacherSubTaskSpec] = []
        required_domains: set[str] = set()
        target_assets: set[str] = set()

        for subtask in composite.subtasks:
            question = subtask.question
            if question is None:
                raise BridgeError(f"Subtask {subtask.answer_tag} is missing GeneratedQuestion")
            template_name = question.template_name
            template_cls = self._get_template(template_name)
            if template_cls is None:
                raise BridgeError(f"Template not found in registry: {template_name}")
            template = template_cls()
            sub_required = list(template.get_required_domains(subtask.validation_info))
            sub_targets = list(template.get_target_assets(subtask.validation_info))
            required_domains.update(sub_required)
            target_assets.update(sub_targets)
            subtasks.append(
                TeacherSubTaskSpec(
                    plugin_name=subtask.plugin_name,
                    template_name=template_name,
                    intent=subtask.intent,
                    answer_tag=subtask.answer_tag,
                    start_url=question.start_url,
                    validation_info=dict(subtask.validation_info),
                    expected_steps=subtask.expected_steps,
                    required_domains=sub_required,
                    target_assets=sub_targets,
                )
            )

        return TeacherTaskSpec(
            task_id=task_id,
            seed=variation_seed,
            templates=[(str(p), str(t)) for p, t in templates],
            subtasks=subtasks,
            combined_intent=composite.combined_intent,
            required_domains=sorted(required_domains),
            target_assets=sorted(target_assets),
            num_subtasks=len(subtasks),
        )

    def to_serializable(self, task_spec: TeacherTaskSpec) -> Dict[str, Any]:
        return asdict(task_spec)
