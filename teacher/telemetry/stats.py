"""Simple result summaries."""

from __future__ import annotations

from teacher.core.types import SolveResult


def summarize_result(result: SolveResult) -> dict:
    score = None if result.validation_summary is None else result.validation_summary.score
    return {
        "success": result.success,
        "score": score,
        "trajectory_steps": len(result.trajectory),
        "evidence_url_count": len(result.evidence_urls),
        "failure_reason": result.failure_reason,
    }
