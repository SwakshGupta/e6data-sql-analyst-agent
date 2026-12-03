"""Compare Phase 1 baseline logs against Phase 2 logs across runs 01..20."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent
PHASE1_DIR = ROOT_DIR / "logs_phase1_baseline"
PHASE2_DIR = ROOT_DIR / "logs"
HIGHLIGHT_RUNS = {"10", "12", "16", "20"}


def _load_run(directory: Path, run_id: str) -> dict[str, Any] | None:
    path = directory / f"run_{run_id}.json"
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def _extract_metrics(data: dict[str, Any] | None) -> tuple[str, int, int, float]:
    if data is None:
        return ("missing", 0, 0, 0.0)
    status = data.get("final_output", {}).get("status", "unknown")
    totals = data.get("totals", {})
    return (
        status,
        int(totals.get("step_count", 0)),
        int(totals.get("total_tokens", 0)),
        float(totals.get("total_latency_ms", 0.0)),
    )


def main() -> None:
    """Print markdown-ready Phase 1 vs. Phase 2 per-run and aggregate comparison tables."""
    run_ids = [f"{i:02d}" for i in range(1, 21)]

    p1_rows: list[tuple[str, int, int, float]] = []
    p2_rows: list[tuple[str, int, int, float]] = []

    print("## Per-Run Comparison (Phase 1 vs. Phase 2)\n")
    print(
        "| Run | P1 Status | P2 Status | P1 Steps | P2 Steps | "
        "P1 Tokens | P2 Tokens | P1 Latency (ms) | P2 Latency (ms) |"
    )
    print(
        "| :--- | :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: |"
    )

    for run_id in run_ids:
        p1 = _extract_metrics(_load_run(PHASE1_DIR, run_id))
        p2 = _extract_metrics(_load_run(PHASE2_DIR, run_id))
        p1_rows.append(p1)
        p2_rows.append(p2)

        label = f"**Run {run_id}**" if run_id in HIGHLIGHT_RUNS else f"Run {run_id}"
        print(
            f"| {label} | {p1[0]} | {p2[0]} | {p1[1]} | {p2[1]} | "
            f"{p1[2]} | {p2[2]} | {p1[3]:.2f} | {p2[3]:.2f} |"
        )

    def _summarize(rows: list[tuple[str, int, int, float]]) -> dict[str, float]:
        present = [r for r in rows if r[0] != "missing"]
        n = len(present) or 1
        passed = sum(1 for r in present if r[0] == "success")
        return {
            "count": float(len(present)),
            "pass_rate": (passed / n) * 100.0,
            "avg_steps": sum(r[1] for r in present) / n,
            "avg_tokens": sum(r[2] for r in present) / n,
            "total_tokens": float(sum(r[2] for r in present)),
            "avg_latency_ms": sum(r[3] for r in present) / n,
        }

    s1 = _summarize(p1_rows)
    s2 = _summarize(p2_rows)

    p1_total_tok = s1["total_tokens"]
    p2_total_tok = s2["total_tokens"]
    tokens_saved_pct = (
        ((p1_total_tok - p2_total_tok) / p1_total_tok) * 100.0
        if p1_total_tok > 0
        else 0.0
    )

    print("\n## Aggregate Benchmark Summary (20 Runs)\n")
    print("| Metric | Phase 1 Baseline | Phase 2 | Delta |")
    print("| :--- | ---: | ---: | ---: |")
    print(
        f"| Pass Rate (%) | {s1['pass_rate']:.1f}% | {s2['pass_rate']:.1f}% | "
        f"{s2['pass_rate'] - s1['pass_rate']:+.1f}% |"
    )
    print(
        f"| Average Steps | {s1['avg_steps']:.2f} | {s2['avg_steps']:.2f} | "
        f"{s2['avg_steps'] - s1['avg_steps']:+.2f} |"
    )
    print(
        f"| Average Tokens / Run | {s1['avg_tokens']:.1f} | {s2['avg_tokens']:.1f} | "
        f"{s2['avg_tokens'] - s1['avg_tokens']:+.1f} |"
    )
    print(
        f"| Average Latency (ms) | {s1['avg_latency_ms']:.2f} | {s2['avg_latency_ms']:.2f} | "
        f"{s2['avg_latency_ms'] - s1['avg_latency_ms']:+.2f} |"
    )
    print(
        f"| Total Tokens (All Runs) | {int(p1_total_tok)} | {int(p2_total_tok)} | "
        f"{tokens_saved_pct:+.1f}% saved |"
    )


if __name__ == "__main__":
    main()
