"""Plain-Python deterministic ReAct Text-to-SQL agent using google-genai."""

from __future__ import annotations

from datetime import datetime, timezone
import json
import re
import time
from typing import Any, Callable

from google import genai
from google.genai import types

from src.logger import FinalOutput, RunLog, StepLog, TotalsLog, save_run_log
from src.tools import (
    execute_sql,
    get_cached_catalog_summary,
    get_sample_rows,
    list_tables_and_schemas,
)

MODEL_NAME = "gemini-3.5-flash-lite"
MAX_STEPS = 6
RETRY_BACKOFF_SECONDS = (15, 30, 60)

SYSTEM_PROMPT = """You are a deterministic Text-to-SQL and CSV Data Analyst Agent.

You MUST obey these rules on every request:
1. Turn 1 Planning Rule: On your very first step (Turn 1), state a concise numbered plan before or alongside your first tool call (unless refusing immediately under Rule 2).
2. Schema-Feasibility Gate: Before writing SQL or calling sample tools, check the Dataset Catalog provided in the user prompt. If the user's question requires a column or metric that does NOT exist in any table (for example, `profit margin` when no `cost_price` column exists, or `email` which is restricted), refuse immediately on Turn 1 with a clear explanation of which column is missing and `Verified SQL Query: None`—do NOT inspect unrelated tables or run substitute queries.
3. Schema-Before-Query Rule: Use the provided Dataset Catalog (which includes column types and categorical values) when writing SQL. Only call `list_tables_and_schemas` or `get_sample_rows` if you need deeper inspection of non-categorical values. Never guess column names or literal values.
4. Read-Only Guardrail: Only generate read-only `SELECT` or `WITH` SQL queries for `execute_sql`. If the user asks to modify or delete data (e.g. DELETE, DROP, UPDATE, INSERT), refuse clearly on Turn 1 without running mutating SQL.
5. Clean Final Answer Rule: In your final response (when no more tool calls are needed), output ONLY:
   - **Answer:** the exact computed answer (if `truncated` is true, explicitly mention that results were truncated)
   - **Verified SQL Query:** the exact SQL query that produced it (or `None` if refused)
   Never repeat your Turn 1 `**Plan:**` text in the final answer."""

TOOL_REGISTRY: dict[str, Callable[..., dict[str, Any]]] = {
    "list_tables_and_schemas": list_tables_and_schemas,
    "get_sample_rows": get_sample_rows,
    "execute_sql": execute_sql,
}


def _extract_text(candidate_content: types.Content | None) -> str:
    """Extract concatenated text parts from a Gemini response Content object."""
    if candidate_content is None or not candidate_content.parts:
        return ""
    texts = [part.text.strip() for part in candidate_content.parts if getattr(part, "text", None)]
    return "\n".join(t for t in texts if t)


def _extract_sql_from_text(text: str) -> str | None:
    """Fallback parser to extract a fenced SQL block from the final answer if needed."""
    match = re.search(r"```sql\s*(.*?)\s*```", text, flags=re.IGNORECASE | re.DOTALL)
    if match:
        return match.group(1).strip()
    return None


def _build_totals(steps: list[StepLog], total_latency_ms: float) -> TotalsLog:
    total_in = sum(s.tokens_in for s in steps)
    total_out = sum(s.tokens_out for s in steps)
    return TotalsLog(
        total_latency_ms=round(total_latency_ms, 2),
        total_tokens_in=total_in,
        total_tokens_out=total_out,
        total_tokens=total_in + total_out,
        step_count=len(steps),
    )


def run_agent(user_question: str, run_id: str | None = None) -> dict[str, Any]:
    """Run the 6-step ReAct loop for a business question and save the flight-recorder log."""
    run_start = time.perf_counter()
    now_utc = datetime.now(timezone.utc)
    resolved_run_id = run_id or now_utc.strftime("%Y%m%d_%H%M%S")
    timestamp_iso = now_utc.isoformat()

    client = genai.Client()
    config = types.GenerateContentConfig( # here is the configuration of agent is happening automatic function is disabled so that our lop can insepct and execute them manually 
        system_instruction=SYSTEM_PROMPT,
        temperature=0.0,
        tools=[list_tables_and_schemas, get_sample_rows, execute_sql],
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )

    catalog_summary = get_cached_catalog_summary()
    initial_prompt = f"{catalog_summary}\n\nUser Question: {user_question}"

    messages: list[types.Content] = [
        types.Content(
            role="user",
            parts=[types.Part.from_text(text=initial_prompt)],
        )
    ]

    plan: str | None = None
    steps: list[StepLog] = []
    seen_calls: set[str] = set()
    last_successful_sql: str | None = None
    final_output = FinalOutput(
        answer="Agent reached the maximum step limit (6) without completing.",
        sql_query=None,
        status="failed",
    )

    for step_num in range(1, MAX_STEPS + 1):
        llm_start = time.perf_counter()
        response = None
        last_exc: Exception | None = None
        for attempt in range(len(RETRY_BACKOFF_SECONDS)):
            try:
                response = client.models.generate_content(
                    model=MODEL_NAME,
                    contents=messages,
                    config=config,
                )
                break
            except Exception as exc:
                last_exc = exc
                err_str = str(exc)
                is_rate_limit = "429" in err_str or "RESOURCE_EXHAUSTED" in err_str
                if is_rate_limit and attempt < len(RETRY_BACKOFF_SECONDS) - 1:
                    wait_s = RETRY_BACKOFF_SECONDS[attempt]
                    print(
                        f"  [run_{resolved_run_id}] Rate limit on step {step_num} "
                        f"(attempt {attempt + 1}/3), retrying in {wait_s}s..."
                    )
                    time.sleep(wait_s)
                    continue
                break

        llm_latency_ms = round((time.perf_counter() - llm_start) * 1000.0, 2)
        if response is None:
            print(f"  [run_{resolved_run_id}] API Error on step {step_num}: {last_exc}")
            final_output = FinalOutput(
                answer=f"API Error on step {step_num}: {last_exc}",
                sql_query=last_successful_sql,
                status="failed",
            )
            break

        usage = response.usage_metadata
        tokens_in = int(getattr(usage, "prompt_token_count", 0) or 0)
        tokens_out = int(getattr(usage, "candidates_token_count", 0) or 0)

        candidate = response.candidates[0] if response.candidates else None
        candidate_content = candidate.content if candidate else None
        thought_text = _extract_text(candidate_content)

        if step_num == 1 and thought_text:
            plan = thought_text

        function_calls = response.function_calls or []
        if function_calls:
            if candidate_content is not None:
                messages.append(candidate_content)

            response_parts: list[types.Part] = []
            for idx, fn_call in enumerate(function_calls):
                tool_name = fn_call.name or ""
                tool_args = dict(fn_call.args) if fn_call.args else {}
                call_key = f"{tool_name}:{json.dumps(tool_args, sort_keys=True)}"

                tool_start = time.perf_counter()
                if call_key in seen_calls:
                    tool_output = {
                        "status": "blocked_duplicate",
                        "message": (
                            "Already executed with identical arguments. "
                            "Synthesize your final answer or refuse now."
                        ),
                    }
                else:
                    seen_calls.add(call_key)
                    tool_fn = TOOL_REGISTRY.get(tool_name)
                    if tool_fn is None:
                        tool_output = {
                            "status": "error",
                            "error_message": f"Unknown tool: {tool_name}",
                        }
                    else:
                        try:
                            tool_output = tool_fn(**tool_args)
                        except Exception as exc:
                            tool_output = {"status": "error", "error_message": str(exc)}
                tool_latency_ms = round((time.perf_counter() - tool_start) * 1000.0, 2)

                if (
                    tool_name == "execute_sql"
                    and isinstance(tool_output, dict)
                    and tool_output.get("status") == "success"
                ):
                    last_successful_sql = tool_args.get("query")

                steps.append(
                    StepLog(
                        step_num=step_num,
                        thought=thought_text if idx == 0 and thought_text else None,
                        tool_name=tool_name,
                        tool_input=tool_args,
                        tool_output=tool_output,
                        llm_latency_ms=llm_latency_ms if idx == 0 else 0.0,
                        tool_latency_ms=tool_latency_ms,
                        tokens_in=tokens_in if idx == 0 else 0,
                        tokens_out=tokens_out if idx == 0 else 0,
                    )
                )

                response_parts.append(
                    types.Part.from_function_response(
                        name=tool_name,
                        response=tool_output,
                    )
                )

            messages.append(types.Content(role="user", parts=response_parts))
            continue

        # No function calls: model produced the final answer.
        steps.append(
            StepLog(
                step_num=step_num,
                thought=thought_text or None,
                tool_name=None,
                tool_input=None,
                tool_output=None,
                llm_latency_ms=llm_latency_ms,
                tool_latency_ms=0.0,
                tokens_in=tokens_in,
                tokens_out=tokens_out,
            )
        )

        final_answer = thought_text or "No answer returned by model."
        resolved_sql = last_successful_sql or _extract_sql_from_text(final_answer)
        final_output = FinalOutput(
            answer=final_answer,
            sql_query=resolved_sql,
            status="success",
        )
        break

    total_latency_ms = (time.perf_counter() - run_start) * 1000.0
    totals = _build_totals(steps, total_latency_ms)

    run_log = RunLog(
        run_id=resolved_run_id,
        timestamp=timestamp_iso,
        user_question=user_question,
        plan=plan,
        steps=steps,
        final_output=final_output,
        totals=totals,
    )
    log_path = save_run_log(run_log)

    return {
        "run_id": resolved_run_id,
        "answer": final_output.answer,
        "sql_query": final_output.sql_query,
        "status": final_output.status,
        "totals": totals.model_dump(),
        "log_path": str(log_path),
    }
