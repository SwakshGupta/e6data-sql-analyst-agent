"""CLI entrypoint for the Phase 1 Text-to-SQL & CSV Data Analyst Agent."""

from __future__ import annotations

import argparse
import sys

from dotenv import load_dotenv

from src.agent import run_agent


def main() -> int:
    """Parse CLI arguments, load environment variables, and run the agent."""
    load_dotenv()

    parser = argparse.ArgumentParser(
        description="Phase 1 Deterministic Text-to-SQL & CSV Data Analyst Agent"
    )
    parser.add_argument(
        "question",
        type=str,
        help="Natural language business question to answer from data/*.csv",
    )
    parser.add_argument(
        "--run-id",
        type=str,
        default=None,
        help="Optional custom run ID for the JSON log filename",
    )
    args = parser.parse_args()

    result = run_agent(user_question=args.question, run_id=args.run_id)

    print(f"Status: {result['status']}")
    print("\n--- Answer ---")
    print(result["answer"])
    print("\n--- Verified SQL Query ---")
    print(result["sql_query"] or "None")
    print("\n--- Metrics ---")
    totals = result["totals"]
    print(
        f"Total Latency: {totals['total_latency_ms']:.2f} ms | "
        f"Tokens (in/out/total): {totals['total_tokens_in']}/"
        f"{totals['total_tokens_out']}/{totals['total_tokens']} | "
        f"Steps: {totals['step_count']}"
    )
    print(f"Log saved to: {result['log_path']}")

    return 0 if result["status"] == "success" else 1


if __name__ == "__main__":
    sys.exit(main())
