#!/usr/bin/env python3

import argparse
import json
from pathlib import Path
from typing import Any


def _parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Convert LiveWeb teacher SFT data to ms-swift-compatible formats."
    )
    parser.add_argument("--input", required=True, help="Source teacher_sft.jsonl path.")
    parser.add_argument("--output", required=True, help="Destination ms-swift jsonl path.")
    parser.add_argument(
        "--format",
        choices=["qwen_native", "ms_swift_agent"],
        default="qwen_native",
        help="Output format. qwen_native preserves assistant.tool_calls/tool_call_id for Qwen-native function-calling.",
    )
    return parser.parse_args()


def _load_arguments(raw_args: Any) -> Any:
    if isinstance(raw_args, str):
        try:
            return json.loads(raw_args)
        except json.JSONDecodeError:
            return raw_args
    return raw_args


def _convert_row_ms_swift_agent(row: dict[str, Any]) -> dict[str, Any]:
    src_messages = row["messages"]
    dst_messages: list[dict[str, Any]] = []

    for idx, message in enumerate(src_messages):
        role = message["role"]

        if role in {"system", "user"}:
            # Keep only the first user turn. Later LiveWeb observations are merged into tool responses.
            if role == "user" and any(prev["role"] in {"assistant", "tool"} for prev in src_messages[:idx]):
                continue
            dst_messages.append({"role": role, "content": message["content"]})
            continue

        if role == "assistant" and message.get("tool_calls"):
            for tool_call in message["tool_calls"]:
                fn = tool_call["function"]
                dst_messages.append(
                    {
                        "role": "tool_call",
                        "content": json.dumps(
                            {
                                "name": fn["name"],
                                "arguments": _load_arguments(fn.get("arguments")),
                            },
                            ensure_ascii=False,
                        ),
                    }
                )
            continue

        if role in {"tool", "tool_response"}:
            payload: dict[str, Any] = {"status": message["content"]}
            next_message = src_messages[idx + 1] if idx + 1 < len(src_messages) else None
            if next_message and next_message["role"] == "user":
                payload["observation"] = next_message["content"]
            dst_messages.append({"role": "tool", "content": json.dumps(payload, ensure_ascii=False)})
            continue

        raise ValueError(f"Unsupported message role: {role}")

    task_id = row.get("task_id")
    seed = row.get("seed")
    return {
        "id": row.get("id") or f"teacher:{task_id}:{seed}",
        "messages": dst_messages,
        "tools": json.dumps(row["tools"], ensure_ascii=False),
        "metadata": {
            "task_id": task_id,
            "seed": seed,
            "success": row.get("success"),
            "score": row.get("score"),
            "teacher_source": row.get("teacher_source"),
            "solver_version": row.get("solver_version"),
            "prompt_serialization_mode": row.get("prompt_serialization_mode"),
            "format": "ms_swift_agent",
        },
    }


def _convert_row_qwen_native(row: dict[str, Any]) -> dict[str, Any]:
    task_id = row.get("task_id")
    seed = row.get("seed")
    messages: list[dict[str, Any]] = []
    src_messages = row["messages"]
    idx = 0

    while idx < len(src_messages):
        message = src_messages[idx]
        role = message["role"]

        if role in {"system", "user"}:
            # Keep only the initial user turn; later page observations are folded into tool results.
            if role == "user" and messages and any(m["role"] in {"assistant", "tool"} for m in messages):
                idx += 1
                continue
            messages.append({"role": role, "content": message["content"]})
            idx += 1
            continue

        if role == "assistant" and message.get("tool_calls"):
            copied = {"role": "assistant", "content": message.get("content"), "tool_calls": [dict(tc) for tc in message["tool_calls"]]}
            messages.append(copied)
            idx += 1
            continue

        if role in {"tool", "tool_response"}:
            content = message.get("content")
            next_message = src_messages[idx + 1] if idx + 1 < len(src_messages) else None
            if next_message and next_message.get("role") == "user":
                observation = next_message.get("content")
                if observation:
                    payload = {"status": content}
                    payload["observation"] = observation
                    content = json.dumps(payload, ensure_ascii=False)
                    idx += 1
            messages.append(
                {
                    "role": "tool",
                    "tool_call_id": message.get("tool_call_id"),
                    "content": content,
                }
            )
            idx += 1
            continue

        messages.append(dict(message))
        idx += 1

    return {
        "id": row.get("id") or f"teacher:{task_id}:{seed}",
        "messages": messages,
        "tools": row["tools"],
        "metadata": {
            "task_id": task_id,
            "seed": seed,
            "success": row.get("success"),
            "score": row.get("score"),
            "teacher_source": row.get("teacher_source"),
            "solver_version": row.get("solver_version"),
            "prompt_serialization_mode": row.get("prompt_serialization_mode"),
            "format": "qwen_native_function_calling",
        },
    }


def main() -> None:
    args = _parse_args()
    input_path = Path(args.input)
    output_path = Path(args.output)
    output_path.parent.mkdir(parents=True, exist_ok=True)

    total = 0
    with input_path.open() as fin, output_path.open("w") as fout:
        for line in fin:
            if not line.strip():
                continue
            row = json.loads(line)
            if args.format == "ms_swift_agent":
                converted = _convert_row_ms_swift_agent(row)
            else:
                converted = _convert_row_qwen_native(row)
            fout.write(json.dumps(converted, ensure_ascii=False) + "\n")
            total += 1

    print(
        json.dumps(
            {
                "input": str(input_path),
                "output": str(output_path),
                "format": args.format,
                "rows": total,
            },
            ensure_ascii=False,
        )
    )


if __name__ == "__main__":
    main()
