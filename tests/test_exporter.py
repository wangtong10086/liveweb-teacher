import json

from teacher.bridge._imports import ensure_arena_on_path
from teacher.core.config import TeacherConfig
from teacher.core.types import (
    BrowserAction,
    Observation,
    SolveResult,
    TeacherSubTaskSpec,
    TeacherTaskSpec,
    TrajectoryEvent,
    ValidationSummary,
)
from teacher.exporter.sft_jsonl import (
    is_online_export_allowed,
    is_trainable_teacher_result,
    solve_result_to_sft_record,
)
from teacher.exporter.trajectory_jsonl import trajectory_record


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
        stats={"arena_system_prompt": "system prompt"},
    )
    record = solve_result_to_sft_record(task, result)
    assert record["messages"][-2]["tool_calls"][0]["function"]["name"] == "stop"
    assert "\"answer1\": \"123.45\"" in record["messages"][-2]["tool_calls"][0]["function"]["arguments"]


def test_trainable_teacher_result_requires_score_one():
    result = SolveResult(
        success=False,
        final_answer={"answer1": ""},
        trajectory=[],
        evidence_urls=[],
        validation_summary=ValidationSummary(score=0.999, success=True),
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
        stats={"arena_system_prompt": "system prompt"},
    )
    coverage_path = tmp_path / "coverage.json"
    coverage_path.write_text(json.dumps({"trainable_templates": ["coingecko_price"]}), encoding="utf-8")
    assert is_online_export_allowed(task, result, coverage_path=coverage_path) is True
    coverage_path.write_text(json.dumps({"trainable_templates": ["taostats_subnet_info"]}), encoding="utf-8")
    assert is_online_export_allowed(task, result, coverage_path=coverage_path) is False


def test_sft_export_reuses_arena_protocol_messages():
    ensure_arena_on_path(TeacherConfig())
    from liveweb_arena.core.agent_protocol import FunctionCallingProtocol
    from liveweb_arena.core.models import BrowserAction as ArenaBrowserAction
    from liveweb_arena.core.models import BrowserObservation, TrajectoryStep

    protocol = FunctionCallingProtocol(strict_compat=True)
    task = TeacherTaskSpec(
        task_id=321,
        seed=7,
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
    prompt = "step prompt"
    event = TrajectoryEvent(
        step_num=0,
        action=BrowserAction("goto", {"url": "https://www.coingecko.com/en/coins/bitcoin"}),
        observation=Observation(
            url="https://www.coingecko.com/en/coins/bitcoin",
            title="Bitcoin",
            accessibility_tree="Bitcoin page",
        ),
        action_result="Success",
        prompt=prompt,
    )
    result = SolveResult(
        success=True,
        final_answer={"answer1": "$100"},
        trajectory=[event],
        evidence_urls=[event.observation.url],
        validation_summary=ValidationSummary(score=1.0, success=True),
        stats={"arena_system_prompt": "arena system prompt"},
    )

    expected_step = protocol.serialize_step(
        TrajectoryStep(
            step_num=0,
            observation=BrowserObservation(
                url=event.observation.url,
                title=event.observation.title,
                accessibility_tree=event.observation.accessibility_tree,
            ),
            action=ArenaBrowserAction(action_type="goto", params={"url": "https://www.coingecko.com/en/coins/bitcoin"}),
            action_result="Success",
            prompt=prompt,
        )
    )
    record = solve_result_to_sft_record(task, result)
    assert record["messages"][0] == {"role": "system", "content": "arena system prompt"}
    assert record["messages"][1:4] == expected_step
    assert record["tools"] == protocol.get_tools()


def test_exporters_drop_wait_actions_from_teacher_outputs():
    task = TeacherTaskSpec(
        task_id=321,
        seed=7,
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
        final_answer={"answer1": "$100"},
        trajectory=[
            TrajectoryEvent(
                step_num=0,
                action=BrowserAction("goto", {"url": "https://www.coingecko.com/en/coins/bitcoin"}),
                observation=Observation(
                    url="https://www.coingecko.com/en/coins/bitcoin",
                    title="Bitcoin",
                    accessibility_tree="Bitcoin page",
                ),
                action_result="Success",
                prompt="p1",
            ),
            TrajectoryEvent(
                step_num=1,
                action=BrowserAction("wait", {"ms": 250}),
                observation=Observation(
                    url="https://www.coingecko.com/en/coins/bitcoin",
                    title="Bitcoin",
                    accessibility_tree="Bitcoin page",
                ),
                action_result="Success",
                prompt="p2",
            ),
        ],
        evidence_urls=["https://www.coingecko.com/en/coins/bitcoin"],
        validation_summary=ValidationSummary(score=1.0, success=True),
        stats={"arena_system_prompt": "arena system prompt"},
    )
    record = solve_result_to_sft_record(task, result)
    tool_names = [
        tc["function"]["name"]
        for message in record["messages"]
        for tc in message.get("tool_calls", [])
    ]
    assert "wait" not in tool_names
    traj = trajectory_record(task, result)
    assert [item["action"]["action_type"] for item in traj["trajectory"]] == ["goto"]
