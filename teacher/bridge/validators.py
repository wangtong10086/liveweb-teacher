"""Validator bridge backed by liveweb-arena template/plugin validation."""

from __future__ import annotations

import os
import json
from typing import Dict, Optional

from teacher.core.config import TeacherConfig
from teacher.core.exceptions import ValidationBridgeError
from teacher.core.types import SolveResult, TeacherTaskSpec, ValidationSummary

from ._imports import ensure_arena_on_path


def _stringify_oracle_value(value: object) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    if isinstance(value, (int, float)):
        return str(value)
    return str(value)


def _normalize_comparable_answer(value: object) -> object:
    if isinstance(value, str):
        text = value.strip()
        if not text:
            return ""
        try:
            return json.loads(text)
        except Exception:
            return " ".join(text.split())
    return value


def _oracle_exact_validation(expected: object, actual: object) -> dict:
    expected_norm = _normalize_comparable_answer(expected)
    actual_norm = _normalize_comparable_answer(actual)
    is_match = expected_norm == actual_norm
    return {
        "score": 1.0 if is_match else 0.0,
        "is_correct": is_match,
        "expected": expected,
        "actual": actual,
        "details": "Oracle exact-match fallback",
    }


class ArenaValidatorBridge:
    """Validate teacher answers using liveweb-arena plugin validators."""

    def __init__(self, config: Optional[TeacherConfig] = None):
        self.config = config or TeacherConfig()
        ensure_arena_on_path(self.config)
        from liveweb_arena.core.gt_collector import set_current_gt_collector
        from liveweb_arena.plugins import get_all_plugins
        from liveweb_arena.core.validators import validate_answers_with_llm
        from liveweb_arena.utils.llm_client import LLMClient

        self._set_current_gt_collector = set_current_gt_collector
        self._plugins = get_all_plugins()
        self._validate_answers_with_llm = validate_answers_with_llm
        self._LLMClient = LLMClient

    @staticmethod
    def _resolve_validator_client():
        base_url = (
            os.getenv("TEACHER_VALIDATOR_BASE_URL")
            or os.getenv("BASE_URL")
            or os.getenv("OPENAI_BASE_URL")
        )
        api_key = (
            os.getenv("TEACHER_VALIDATOR_API_KEY")
            or os.getenv("API_KEY")
            or os.getenv("CHUTES_API_KEY")
            or os.getenv("OPENAI_API_KEY")
        )
        if not base_url or not api_key:
            return None
        return base_url, api_key

    async def build_oracle_answers(
        self,
        task: TeacherTaskSpec,
        gt_collector: object | None = None,
    ) -> Dict[str, str]:
        if gt_collector is not None:
            self._set_current_gt_collector(gt_collector)
        answers: Dict[str, str] = {}
        try:
            for subtask in task.subtasks:
                plugin_cls = self._plugins.get(subtask.plugin_name)
                if plugin_cls is None:
                    raise ValidationBridgeError(f"Unknown plugin: {subtask.plugin_name}")
                plugin = plugin_cls()
                gt_result = await plugin.get_ground_truth(subtask.validation_info)
                if getattr(gt_result, "success", False):
                    answers[subtask.answer_tag] = _stringify_oracle_value(gt_result.value)
                else:
                    answers[subtask.answer_tag] = ""
        finally:
            if gt_collector is not None:
                self._set_current_gt_collector(None)
        return answers

    async def validate(
        self,
        task: TeacherTaskSpec,
        solve_result: SolveResult,
        gt_collector: object | None = None,
    ) -> ValidationSummary:
        oracle_answers = await self.build_oracle_answers(task, gt_collector=gt_collector)
        details = []
        validation_rules: Dict[str, str] = {}
        validation_subtasks = []
        pre_failed_validations = []
        for subtask in task.subtasks:
            plugin_cls = self._plugins.get(subtask.plugin_name)
            if plugin_cls is None:
                raise ValidationBridgeError(f"Unknown plugin: {subtask.plugin_name}")
            plugin = plugin_cls()
            validation_rules[subtask.answer_tag] = plugin.get_validation_rules(subtask.validation_info)
            expected = oracle_answers.get(subtask.answer_tag, "")
            if expected == "":
                pre_failed_validations.append(
                    {
                        "answer_tag": subtask.answer_tag,
                        "plugin_name": subtask.plugin_name,
                        "template_name": subtask.template_name,
                        "score": 0.0,
                        "is_correct": False,
                        "expected": None,
                        "actual": solve_result.final_answer.get(subtask.answer_tag, ""),
                        "details": "Ground truth unavailable",
                    }
                )
            else:
                validation_subtasks.append(subtask)

        details = list(pre_failed_validations)
        client_cfg = self._resolve_validator_client()
        if validation_subtasks and client_cfg is not None:
            base_url, api_key = client_cfg
            llm_client = self._LLMClient(base_url=base_url, api_key=api_key)
            llm_validations = await self._validate_answers_with_llm(
                llm_client=llm_client,
                subtasks=validation_subtasks,
                answers=solve_result.final_answer,
                ground_truths=oracle_answers,
                validation_rules=validation_rules,
            )
            for item in llm_validations:
                answer_tag = item.get("answer_tag")
                matching = next((s for s in validation_subtasks if s.answer_tag == answer_tag), None)
                details.append(
                    {
                        "answer_tag": answer_tag,
                        "plugin_name": "" if matching is None else matching.plugin_name,
                        "template_name": "" if matching is None else matching.template_name,
                        "score": float(item.get("score", 0.0)),
                        "is_correct": bool(item.get("is_correct", False)),
                        "expected": item.get("expected"),
                        "actual": item.get("actual"),
                        "details": item.get("reasoning", ""),
                    }
                )
        else:
            for subtask in validation_subtasks:
                answer = str(solve_result.final_answer.get(subtask.answer_tag, ""))
                detail = _oracle_exact_validation(oracle_answers.get(subtask.answer_tag, ""), answer)
                details.append(
                    {
                        "answer_tag": subtask.answer_tag,
                        "plugin_name": subtask.plugin_name,
                        "template_name": subtask.template_name,
                        **detail,
                    }
                )

        details.sort(key=lambda item: item.get("answer_tag", ""))
        total_score = sum(float(item.get("score", 0.0)) for item in details)
        score = total_score / max(task.num_subtasks, 1)
        return ValidationSummary(
            score=score,
            success=score >= 0.8,
            answer_details=details,
            failure_reason=None if score >= 0.8 else "teacher_validation_failed",
            metadata={"num_subtasks": task.num_subtasks},
        )
