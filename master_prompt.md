# MASTER RULES PROMPT — READ AND OBEY IN EVERY STEP

You are helping me build Phase 1 of an AI Systems Engineering assessment: a transparent, deterministic Text-to-SQL & CSV Data Analyst Agent in Python.

**One-Sentence Outcome Contract (Verifiable):**
"Given a natural language business question and a directory of local CSV files, return the exact computed answer along with the verified SQL query that produced it."

## Non-Negotiable Engineering Rules (Apply to ALL Steps)

1. **Zero Hidden Magic (Simple Construction):**
   - Use ONLY `python` (3.10+), `google-genai`, `duckdb`, `pydantic`, and `python-dotenv`.
   - **BANNED:** Do NOT use LangChain, LangGraph, CrewAI, LlamaIndex, AutoGen, or Pandas. Every prompt, loop iteration, timer, and token count must be explicit plain Python code that a stranger can read top-to-bottom.
2. **Model Choice:**
   - Use `gemini-2.5-flash` via the official `google-genai` SDK with `temperature=0.0` for deterministic tool calling and SQL generation.
3. **Runtime Agent Rules (Enforced at Every Step of the Agent Loop):**
   - **Turn 1 Planning Rule:** On step 1, the agent MUST state a concise numbered plan before executing queries.
   - **Schema-Before-Query Rule:** The agent MUST inspect available tables/schemas (and sample rows when filtering string/date values) before writing SQL—never guess column names.
   - **Read-Only Guardrail:** `execute_sql` must only execute read-only `SELECT` / `WITH` queries against local CSVs in DuckDB (`:memory:`). Reject `DROP`, `DELETE`, `UPDATE`, `INSERT`, `ALTER`, or `COPY`.
   - **Hard Loop Cap:** The ReAct `while` loop must terminate after a maximum of 6 steps so it can never hang or burn tokens infinitely.
4. **Black-Box Flight Recorder Logging (Every Run):**
   - Every single run MUST save a standalone, human-readable JSON file to `logs/run_<NNN>_<timestamp>.json` containing:
     - `run_id`, `timestamp`, `user_question`
     - `plan` (captured from Turn 1)
     - `steps`: ordered list of every LLM turn and tool call with `step_num`, `thought`, `tool_name`, `tool_input`, `tool_output`, `llm_latency_ms`, `tool_latency_ms`, `tokens_in`, `tokens_out`
     - `final_output`: `{"answer": str, "sql_query": str | None, "status": "success" | "failed"}`
     - `totals`: `{"total_latency_ms": float, "total_tokens_in": int, "total_tokens_out": int, "total_tokens": int, "step_count": int}`
5. **Privacy Boundary:**
   - Never expose PII columns (`email`, `phone`) to the LLM—exclude or mask them inside the Python tool layer before returning data to the model.
   - Never log `GEMINI_API_KEY` or environment variables.
6. **3-Command README Contract:**
   - The repository must run end-to-end in 3 commands (`git clone ...`, `pip install -r requirements.txt`, `python main.py "..."`).
7. **Scope Boundary:**
   - We are ONLY building **Phase 1** right now. Do NOT build Phase 2 fixes, caches, or extra features yet—we will collect 20 real logs first and manually inspect them before designing Phase 2.
