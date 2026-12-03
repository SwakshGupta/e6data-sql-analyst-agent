# Deterministic Text-to-SQL & CSV Data Analyst Agent

> **Outcome Contract:** *"Given a natural-language business question and a directory of local CSV files, return the exact computed answer along with the verified SQL query that produced it."*

---

## Quickstart (Runs in 3 Commands)

> Before running `main.py`, copy `.env.example` to `.env` and add your `GEMINI_API_KEY`.

```bash
pip install -r requirements.txt
python data/generate_data.py
python main.py "What is the total order revenue by customer segment?"
```

---

## Architecture & Safety Guardrails

Built in plain Python (`google-genai`, `duckdb`, `pydantic`, `python-dotenv` only—zero LangChain, LangGraph, or Pandas) so every prompt, loop iteration, timer, and token count is explicit and auditable:

- **Orchestrator (`src/agent.py`):** 6-step deterministic ReAct (`Reason -> Act`) loop using `gemini-3.5-flash-lite` (`temperature=0.0`, `AutomaticFunctionCallingConfig(disable=True)`), with a Turn 1 planning rule, Schema-Feasibility Gate, `seen_calls` duplicate-call guard, and 3-attempt exponential backoff (`15s`, `30s`, `60s`) for `429` / `RESOURCE_EXHAUSTED` rate limits.
- **Execution & Privacy (`src/tools.py`):** In-memory DuckDB (`:memory:`) querying `customers.csv`, `products.csv`, `orders.csv`, and `refunds.csv` directly with zero ETL movement, hard redaction of `customers.email`, read-only `SELECT`/`WITH` SQL allowlist, and a 50-row / `3,500`-character payload cap (`truncated: true` + `total_matching_rows`).
- **Flight Recorder (`src/logger.py`):** Structured Pydantic JSON logs (`logs/run_<id>.json`) capturing the Turn 1 plan, per-step tool calls, separated LLM/tool latencies, token usage, and final output.

---

## Phase 2 Improvements & Benchmark Results

Two log-driven upgrades were implemented after inspecting the 20 Phase 1 baseline logs (`logs_phase1_baseline/`):

1. **Schema-Feasibility Refusal & Duplicate-Call Guard (`Run 16` fix):** Stops immediately on Turn 1 when required columns (e.g., `cost_price` for profit margin) do not exist in any table, cutting `Run 16` from a 7-step timeout (`8,416` tokens) to a 1-step refusal (`930` tokens).
2. **SHA-256 Cached Catalog & Categorical Profiler:** Fingerprints `data/*.csv` metadata (`filename`, `size`, `mtime`) to cache schemas and low-cardinality column values (`status`, `segment`, `category`, `region`), eliminating 71.4% of redundant discovery calls.

### Before vs. After (20-Query Suite)

| Metric | Phase 1 Baseline | Phase 2 | Delta |
| :--- | ---: | ---: | ---: |
| **Pass Rate** | `90.0% (18/20)` | **`100.0% (20/20)`** | **`+10.0%`** |
| **Average Steps / Run** | `4.60` | **`1.85`** | **`-59.8%`** |
| **Average Tokens / Run** | `4,942` | **`2,059`** | **`-58.3%`** |
| **Average Latency / Run** | `3,959 ms` | **`2,098 ms`** | **`-47.0%`** |

---

## Reproducing Benchmarks & Project Structure

Run the 20-query evaluation suite (`16.0s` inter-run delay) and compare against the Phase 1 baseline:

```bash
python eval_20.py
python compare_phases.py
```

```text
.
├── .env.example          # GEMINI_API_KEY template
├── .gitignore            # Excludes .env, logs/, logs_phase1_baseline/, phases/, theory/, __pycache__/
├── README.md             # Outcome contract, architecture, and Phase 2 benchmarks
├── requirements.txt      # google-genai, duckdb, pydantic, python-dotenv
├── main.py               # CLI entrypoint
├── eval_20.py            # 20-query sequential stress test (Simple, Joins, Edge Cases, Safety)
├── compare_phases.py     # Side-by-side Phase 1 vs. Phase 2 benchmark table generator
├── data/
│   ├── generate_data.py  # Reproducible (seed=42) relational CSV generator
│   ├── customers.csv     # 50 rows
│   ├── products.csv      # 25 rows
│   ├── orders.csv        # 200 rows
│   └── refunds.csv       # 30 rows
└── src/
    ├── __init__.py
    ├── agent.py          # 6-step ReAct loop, Schema-Feasibility Gate, dedup & 429 retry
    ├── logger.py         # Pydantic RunLog schema & JSON flight-recorder writer
    └── tools.py          # DuckDB (:memory:) tools, SHA-256 catalog cache, PII & payload guardrails
```
