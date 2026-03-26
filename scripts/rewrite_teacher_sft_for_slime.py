#!/usr/bin/env python3
from __future__ import annotations

import argparse
import json
from pathlib import Path

from teacher.exporter.sft_jsonl import normalize_messages_for_slime


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="Rewrite teacher_sft.jsonl into slime-compatible prompt format.")
    parser.add_argument("--input", required=True)
    parser.add_argument("--output", required=True)
    return parser.parse_args()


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
            row["messages"] = normalize_messages_for_slime(list(row.get("messages") or []))
            row["prompt_serialization_mode"] = "arena_protocol_slime_sft"
            dst.write(json.dumps(row, ensure_ascii=False) + "\n")
            rows += 1
    print(json.dumps({"input": str(input_path), "output": str(output_path), "rows": rows}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
