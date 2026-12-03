"""Pydantic schemas and JSON flight recorder for Phase 1 agent runs."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, Field

LOGS_DIR = Path(__file__).resolve().parent.parent / "logs"


class StepLog(BaseModel):
    """Single LLM turn and optional tool execution record."""

    step_num: int
    thought: str | None = None
    tool_name: str | None = None
    tool_input: dict[str, Any] | None = None
    tool_output: dict[str, Any] | None = None
    llm_latency_ms: float = 0.0
    tool_latency_ms: float = 0.0
    tokens_in: int = 0
    tokens_out: int = 0


class FinalOutput(BaseModel):
    """Final outcome of an agent run."""

    answer: str
    sql_query: str | None = None
    status: Literal["success", "failed"]


class TotalsLog(BaseModel):
    """Aggregated latency, token, and step metrics for a run."""

    total_latency_ms: float
    total_tokens_in: int
    total_tokens_out: int
    total_tokens: int
    step_count: int


class RunLog(BaseModel):
    """Complete standalone flight-recorder log for a single run."""

    run_id: str
    timestamp: str
    user_question: str
    plan: str | None = None
    steps: list[StepLog] = Field(default_factory=list)
    final_output: FinalOutput
    totals: TotalsLog


def save_run_log(run_log: RunLog) -> Path:
    """Persist a RunLog to logs/run_<run_id>.json with human-readable indentation."""
    LOGS_DIR.mkdir(parents=True, exist_ok=True)
    log_path = LOGS_DIR / f"run_{run_log.run_id}.json"
    log_path.write_text(run_log.model_dump_json(indent=2), encoding="utf-8")
    return log_path
