#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Rewrite teacher SFT data to a slime-trainable JSONL format.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    return parser.parse_args()


def stable_id(task_id: int, seed: int) -> str:
    return f"teacher:{task_id}:{seed}"


def rewrite_row(row: dict) -> dict:
    task_id = int(row["task_id"])
    seed = int(row["seed"])
    messages = []
    stop_call_ids = set()
    for message in row["messages"]:
        if message.get("role") == "assistant":
            for tc in message.get("tool_calls") or []:
                if (tc.get("function") or {}).get("name") == "stop":
                    stop_call_ids.add(tc.get("id"))
    for message in row["messages"]:
        copied = dict(message)
        if copied.get("role") == "tool" and copied.get("tool_call_id") in stop_call_ids:
            copied["content"] = "Task completed"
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
            "prompt_serialization_mode": row.get("prompt_serialization_mode", "arena_protocol_slime_sft"),
        },
        "tools": row["tools"],
    }


def main() -> None:
    args = parse_args()
    input_path = Path(args.input).resolve()
    output_path = Path(args.output).resolve()
    output_path.parent.mkdir(parents=True, exist_ok=True)
    rows = 0
    with input_path.open("r", encoding="utf-8") as src, output_path.open("w", encoding="utf-8") as dst:
        for line in src:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            dst.write(json.dumps(rewrite_row(row), ensure_ascii=False) + "\n")
            rows += 1
    print(json.dumps({"input": str(input_path), "output": str(output_path), "rows": rows}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
