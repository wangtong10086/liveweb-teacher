#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
import re
from pathlib import Path


OLD_RESPONSE_RULES = (
    "## Response Rules\n\n"
    "- You must use OpenAI function calling / tool calls for every action.\n"
    "- Do not output natural language explanations before or after a tool call.\n"
    "- Do not output chain-of-thought, hidden reasoning, analysis, or planning text.\n"
    "- Do not output <think>, </think>, <tool_call>, XML, markdown code fences, or raw JSON in message text.\n"
    "- Your assistant message should contain only the tool call selected by the model.\n"
    "- If you have enough information, call the stop tool immediately with the final answers.\n"
    "- Never describe what you are about to do in text; just call the correct tool.\n\n"
)

OLD_TIPS = (
    "## Tips\n\n"
    "- First analyze the task and decide which website to visit\n"
    "- Use the goto tool to navigate to the appropriate URL\n"
    "- Only visit allowed domains\n"
    "- Finish data collection for one subtask, then move on\n"
    "- Keep responses action-only; no commentary\n"
)

OLD_USER_SUFFIX = (
    "Return only a tool call. Do not output any text explanation, <think> block, XML tag, markdown, or raw JSON."
)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Rewrite teacher SFT data to exact legacy slime SFT format.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    return parser.parse_args()


def normalize_system_prompt(content: str) -> str:
    task_split = content.split("## Tasks to Complete", 1)
    if len(task_split) != 2:
        return content
    _, rest = task_split
    tasks_and_after = "## Tasks to Complete" + rest
    tasks_part, _, _tips = tasks_and_after.partition("## Tips")
    return (
        "You are a web automation agent that interacts with real websites to complete tasks.\n\n"
        "You have access to a browser and can navigate to any website to gather information.\n"
        "Use the provided tools to interact with the browser.\n\n"
        + OLD_RESPONSE_RULES
        + tasks_part.rstrip()
        + "\n\n"
        + OLD_TIPS
    )


def normalize_user_prompt(content: str) -> str:
    text = content
    text = text.replace(
        "Return only a tool call. Do not output any text explanation, <think> block, XML tag, markdown, or raw JSON.",
        "",
    ).rstrip()
    text = re.sub(r"\*\*Step (\d+)/(\d+)\*\* \((\d+) steps remaining\)", lambda m: f"**Step {m.group(1)}/40** ({40-int(m.group(1))} steps remaining)", text)
    if "What is your next action? Use one of the available tools." in text:
        text = text.rstrip() + "\n" + OLD_USER_SUFFIX
    return text


def stable_id(task_id: int, seed: int) -> str:
    return f"teacher:{task_id}:{seed}"


def rewrite_row(row: dict) -> dict:
    task_id = int(row["task_id"])
    seed = int(row["seed"])
    messages = []
    for message in row["messages"]:
        copied = dict(message)
        if copied.get("role") == "system" and isinstance(copied.get("content"), str):
            copied["content"] = normalize_system_prompt(copied["content"])
        elif copied.get("role") == "user" and isinstance(copied.get("content"), str):
            copied["content"] = normalize_user_prompt(copied["content"])
        elif copied.get("role") == "tool":
            tool_call_id = copied.get("tool_call_id")
            copied["content"] = "Task completed" if tool_call_id and any(
                am.get("role") == "assistant"
                and any(tc.get("id") == tool_call_id and (tc.get("function") or {}).get("name") == "stop"
                        for tc in (am.get("tool_calls") or []))
                for am in row["messages"]
            ) else copied.get("content", "Success")
        messages.append(copied)

    return {
        "id": stable_id(task_id, seed),
        "messages": messages,
        "metadata": {
            "source": "liveweb_teacher",
            "task_id": task_id,
            "seed": seed,
            "teacher_source": row.get("teacher_source"),
            "solver_version": row.get("solver_version"),
            "score": row.get("score"),
            "success": row.get("success"),
            "prompt_serialization_mode": "slime_legacy_exact",
        },
        "tools": row["tools"],
    }


def main() -> None:
    args = parse_args()
    input_path = Path(args.input).resolve()
    output_path = Path(args.output).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with input_path.open("r", encoding="utf-8") as src, output_path.open("w", encoding="utf-8") as dst:
        for line in src:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            dst.write(json.dumps(rewrite_row(row), ensure_ascii=False) + "\n")
            count += 1
    print(json.dumps({"input": str(input_path), "output": str(output_path), "rows": count}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
