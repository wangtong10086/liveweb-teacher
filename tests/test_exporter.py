import json

from teacher.core.types import SolveResult, TeacherSubTaskSpec, TeacherTaskSpec, ValidationSummary
from teacher.exporter.sft_jsonl import (
    is_online_export_allowed,
    is_trainable_teacher_result,
    solve_result_to_sft_record,
)


def test_sft_export_contains_stop_tool_call():
    task = TeacherTaskSpec(
        task_id=123,
        seed=99,
        templates=[("stooq", "stooq_price")],
        subtasks=[],
        combined_intent="test intent",
        required_domains=[],
        target_assets=[],
        num_subtasks=1,
    )
    result = SolveResult(
        success=True,
        final_answer={"answer1": "123.45"},
        trajectory=[],
        evidence_urls=["https://stooq.com/q/?s=aapl.us"],
        validation_summary=ValidationSummary(score=1.0, success=True),
    )
    record = solve_result_to_sft_record(task, result)
    assert record["messages"][-1]["tool_calls"][0]["function"]["name"] == "stop"
    assert "\"answer1\": \"123.45\"" in record["messages"][-1]["tool_calls"][0]["function"]["arguments"]


def test_trainable_teacher_result_requires_strict_success():
    result = SolveResult(
        success=False,
        final_answer={"answer1": ""},
        trajectory=[],
        evidence_urls=[],
        validation_summary=ValidationSummary(score=0.7, success=False),
    )
    assert is_trainable_teacher_result(result) is False


def test_online_export_allowed_respects_coverage_file(tmp_path):
    task = TeacherTaskSpec(
        task_id=123,
        seed=99,
        templates=[("coingecko", "coingecko_price")],
        subtasks=[
            TeacherSubTaskSpec(
                plugin_name="coingecko",
                template_name="coingecko_price",
                intent="price",
                answer_tag="answer1",
                start_url="https://www.coingecko.com/en/coins/bitcoin",
                validation_info={},
            )
        ],
        combined_intent="test intent",
        required_domains=[],
        target_assets=[],
        num_subtasks=1,
    )
    result = SolveResult(
        success=True,
        final_answer={"answer1": "$1"},
        trajectory=[],
        evidence_urls=[],
        validation_summary=ValidationSummary(score=1.0, success=True),
    )
    coverage_path = tmp_path / "coverage.json"
    coverage_path.write_text(json.dumps({"trainable_templates": ["coingecko_price"]}), encoding="utf-8")
    assert is_online_export_allowed(task, result, coverage_path=coverage_path) is True
    coverage_path.write_text(json.dumps({"trainable_templates": ["taostats_subnet_info"]}), encoding="utf-8")
    assert is_online_export_allowed(task, result, coverage_path=coverage_path) is False
