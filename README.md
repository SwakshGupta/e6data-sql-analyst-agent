# Transparent, Deterministic Text-to-SQL & CSV Data Analyst Agent

**Outcome Contract:**
> Given a natural language business question and a directory of local CSV files, return the exact computed answer along with the verified SQL query that produced it.

## High-Level Design (HLD)

- **Plain-Python ReAct Loop (`src/agent.py`):** Uses `google-genai` (`gemini-3.5-flash-lite`, `temperature=0.0`) with `AutomaticFunctionCallingConfig(disable=True)` so an explicit 6-step `for` loop intercepts, times, and logs every LLM turn and tool call. Includes a Schema-Feasibility Gate (Turn 1 refusal for missing/restricted columns), `seen_calls` duplicate-call guard, and 3-attempt exponential backoff (`15s`, `30s`, `60s`) for `429` / `RESOURCE_EXHAUSTED` rate limits.
- **Deterministic DuckDB Tool Layer (`src/tools.py`):** Executes read-only `SELECT` / `WITH` queries against local CSVs registered as in-memory DuckDB (`:memory:`) views.
  - `get_cached_catalog_summary()`: File-hash cached schema + low-cardinality categorical value profiler (`ThreadPoolExecutor`) injected into the initial prompt.
  - `list_tables_and_schemas()`: Inspects all 4 CSVs concurrently using `concurrent.futures.ThreadPoolExecutor`.
  - `get_sample_rows(table_name, limit=3)`: Validates against an explicit table allowlist and returns JSON-serializable sample rows.
  - `execute_sql(query)`: Rejects mutating/DDL SQL (`DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, `COPY`, etc.), enforces a 50-row cap and `MAX_OUTPUT_CHARS = 3500` character budget (`truncated: true` + `total_matching_rows` if exceeded), and returns structured results.
- **Privacy Boundary:** PII columns (`email`, `phone`) are explicitly excluded in `get_cached_catalog_summary()`, `list_tables_and_schemas()`, `get_sample_rows()`, and the DuckDB `customers` view (`SELECT * EXCLUDE (email)`), so PII never reaches the LLM. `GEMINI_API_KEY` and environment variables are never logged.
- **Black-Box Flight Recorder (`src/logger.py`):** Every run writes a standalone JSON trace to `logs/run_<run_id>.json` with `run_id`, `timestamp`, `user_question`, Turn 1 `plan`, per-step `thought`, `tool_name`, `tool_input`, `tool_output`, `llm_latency_ms`, `tool_latency_ms`, `tokens_in`, `tokens_out`, `final_output`, and `totals`.

## Quickstart (3 Commands)

> Before running `main.py`, copy `.env.example` to `.env` and set your `GEMINI_API_KEY`.

```bash
pip install -r requirements.txt
python data/generate_data.py
python main.py "What is the total order revenue by customer segment?"
```

## 20-Query Evaluation & Phase 1 vs. Phase 2 Benchmark

After setting `GEMINI_API_KEY` in `.env`, run the 20-query evaluation suite (`16.0s` delay between runs to respect free-tier RPM limits) to generate `logs/run_01.json` through `logs/run_20.json`:

```bash
python eval_20.py
```

To compare Phase 2 logs (`logs/`) against the saved Phase 1 baseline (`logs_phase1_baseline/`):

```bash
python compare_phases.py
```
