#!/usr/bin/env python3
"""Deduplicate teacher export files by (task_id, seed), keeping the latest record."""

from __future__ import annotations

import argparse
import json
from pathlib import Path


def _dedupe_jsonl(path: Path) -> tuple[int, int]:
    if not path.exists():
        return 0, 0
    rows: list[tuple[tuple[int, int], str]] = []
    latest_index: dict[tuple[int, int], int] = {}
    for idx, line in enumerate(path.read_text(encoding="utf-8").splitlines()):
        if not line.strip():
            continue
        row = json.loads(line)
        key = (int(row["task_id"]), int(row["seed"]))
        rows.append((key, json.dumps(row, ensure_ascii=False)))
        latest_index[key] = idx
    deduped = [
        serialized
        for idx, (key, serialized) in enumerate(rows)
        if latest_index[key] == idx
    ]
    backup = path.with_suffix(path.suffix + ".dedupe.bak")
    if not backup.exists():
        path.rename(backup)
    else:
        path.unlink()
    path.write_text("\n".join(deduped) + ("\n" if deduped else ""), encoding="utf-8")
    return len(rows), len(deduped)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--run-dir", required=True)
    args = parser.parse_args()

    run_dir = Path(args.run_dir)
    stats = {}
    for name in ["teacher_trajectories.jsonl", "teacher_sft.jsonl"]:
        before, after = _dedupe_jsonl(run_dir / name)
        stats[name] = {"before": before, "after": after}
    print(json.dumps({"run_dir": str(run_dir), "stats": stats}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
