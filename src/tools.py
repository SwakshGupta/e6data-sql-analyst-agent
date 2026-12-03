"""Plain-Python DuckDB tools for inspecting CSV schemas, sampling rows, and running read-only SQL."""

from __future__ import annotations

import concurrent.futures
from datetime import date, datetime
from decimal import Decimal
import hashlib
import json
from pathlib import Path
import re
from typing import Any

import duckdb

DATA_DIR = Path(__file__).resolve().parent.parent / "data"

TABLE_FILES: dict[str, Path] = {
    "customers": DATA_DIR / "customers.csv",
    "products": DATA_DIR / "products.csv",
    "orders": DATA_DIR / "orders.csv",
    "refunds": DATA_DIR / "refunds.csv",
}

PII_COLUMNS = {"email", "phone"}
MAX_RESULT_ROWS = 50
MAX_OUTPUT_CHARS = 3500
MAX_CATEGORICAL_DISTINCT = 10
_CATALOG_CACHE: dict[str, str] = {}
FORBIDDEN_SQL_KEYWORDS = re.compile(
    r"\b(DROP|DELETE|UPDATE|INSERT|ALTER|COPY|CREATE|REPLACE|TRUNCATE|ATTACH|DETACH|PRAGMA)\b",
    re.IGNORECASE,
)


def _to_json_value(value: Any) -> Any:
    """Convert DuckDB/Python scalar values into JSON-serializable primitives."""
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, Decimal):
        return float(value)
    return str(value)


def _strip_pii_from_row(row: dict[str, Any]) -> dict[str, Any]:
    """Remove PII columns from a row dict before returning it to the LLM."""
    return {
        key: _to_json_value(val)
        for key, val in row.items()
        if key.lower() not in PII_COLUMNS
    }


def _register_csv_views(conn: duckdb.DuckDBPyConnection) -> None:
    """Register all 4 local CSV files as read-only DuckDB views, excluding PII columns."""
    for table_name, csv_path in TABLE_FILES.items():
        if not csv_path.exists():
            raise FileNotFoundError(f"Missing CSV file: {csv_path}")
        escaped_path = str(csv_path).replace("'", "''")
        if table_name == "customers":
            conn.execute(
                f"CREATE OR REPLACE VIEW {table_name} AS "
                f"SELECT * EXCLUDE (email) FROM read_csv_auto('{escaped_path}', header=true)"
            )
        else:
            conn.execute(
                f"CREATE OR REPLACE VIEW {table_name} AS "
                f"SELECT * FROM read_csv_auto('{escaped_path}', header=true)"
            )


def _inspect_single_table(table_name: str, csv_path: Path) -> dict[str, Any]:
    """Inspect a single CSV file in its own in-memory DuckDB connection."""
    if not csv_path.exists():
        return {"table_name": table_name, "error": f"CSV file not found: {csv_path}"}

    escaped_path = str(csv_path).replace("'", "''")
    conn = duckdb.connect(":memory:")
    try:
        row_count = conn.execute(
            f"SELECT COUNT(*) FROM read_csv_auto('{escaped_path}', header=true)"
        ).fetchone()[0]
        schema_rows = conn.execute(
            f"DESCRIBE SELECT * FROM read_csv_auto('{escaped_path}', header=true)"
        ).fetchall()
        columns = [
            {"name": col_name, "type": col_type}
            for col_name, col_type, *_ in schema_rows
            if col_name.lower() not in PII_COLUMNS
        ]
        return {
            "table_name": table_name,
            "row_count": int(row_count),
            "columns": columns,
        }
    finally:
        conn.close()


def list_tables_and_schemas() -> dict[str, Any]:
    """List all available CSV tables, row counts, and non-PII column schemas concurrently."""
    with concurrent.futures.ThreadPoolExecutor(max_workers=len(TABLE_FILES)) as executor:
        futures = {
            executor.submit(_inspect_single_table, table_name, csv_path): table_name
            for table_name, csv_path in TABLE_FILES.items()
        }
        results_by_table: dict[str, dict[str, Any]] = {}
        for future in concurrent.futures.as_completed(futures):
            table_name = futures[future]
            results_by_table[table_name] = future.result()

    ordered_tables = [results_by_table[name] for name in TABLE_FILES]
    return {"status": "success", "tables": ordered_tables}


def _compute_data_hash() -> str:
    """Compute a SHA-256 hash over CSV filenames, mtimes, and sizes for cache invalidation."""
    hasher = hashlib.sha256()
    for table_name, csv_path in sorted(TABLE_FILES.items()):
        if csv_path.exists():
            stat = csv_path.stat()
            hasher.update(f"{table_name}:{csv_path.name}:{stat.st_mtime_ns}:{stat.st_size}".encode())
        else:
            hasher.update(f"{table_name}:missing".encode())
    return hasher.hexdigest()


def _profile_single_table(table_name: str, csv_path: Path) -> dict[str, Any]:
    """Inspect schema and low-cardinality VARCHAR values for a single CSV table."""
    info = _inspect_single_table(table_name, csv_path)
    if "error" in info:
        return info

    escaped_path = str(csv_path).replace("'", "''")
    conn = duckdb.connect(":memory:")
    try:
        for col in info["columns"]:
            col_name = col["name"]
            col_lower = col_name.lower()
            is_identifier = col_lower.endswith("_id") or col_lower in {"name", "product_name"}
            if col["type"].upper() == "VARCHAR" and not is_identifier:
                quoted_col = '"' + col_name.replace('"', '""') + '"'
                distinct_count = conn.execute(
                    f"SELECT COUNT(DISTINCT {quoted_col}) FROM read_csv_auto('{escaped_path}', header=true)"
                ).fetchone()[0]
                if 0 < distinct_count <= MAX_CATEGORICAL_DISTINCT:
                    distinct_rows = conn.execute(
                        f"SELECT DISTINCT {quoted_col} FROM read_csv_auto('{escaped_path}', header=true) "
                        f"WHERE {quoted_col} IS NOT NULL ORDER BY 1"
                    ).fetchall()
                    col["distinct_values"] = [str(r[0]) for r in distinct_rows]
        return info
    finally:
        conn.close()


def get_cached_catalog_summary() -> str:
    """Return a cached compact schema + categorical value summary keyed by CSV file hash."""
    data_hash = _compute_data_hash()
    if data_hash in _CATALOG_CACHE:
        return _CATALOG_CACHE[data_hash]

    with concurrent.futures.ThreadPoolExecutor(max_workers=len(TABLE_FILES)) as executor:
        futures = {
            executor.submit(_profile_single_table, table_name, csv_path): table_name
            for table_name, csv_path in TABLE_FILES.items()
        }
        results_by_table: dict[str, dict[str, Any]] = {}
        for future in concurrent.futures.as_completed(futures):
            table_name = futures[future]
            results_by_table[table_name] = future.result()

    lines = ["Dataset Catalog (read-only DuckDB views; PII columns excluded):"]
    for table_name in TABLE_FILES:
        info = results_by_table[table_name]
        if "error" in info:
            lines.append(f"- {table_name}: ERROR ({info['error']})")
            continue
        col_parts: list[str] = []
        for col in info["columns"]:
            if "distinct_values" in col:
                col_parts.append(f"{col['name']} ({col['type']}: {col['distinct_values']})")
            else:
                col_parts.append(f"{col['name']} ({col['type']})")
        lines.append(f"- {table_name} ({info['row_count']} rows): {', '.join(col_parts)}")

    summary = "\n".join(lines)
    _CATALOG_CACHE[data_hash] = summary
    return summary


def get_sample_rows(table_name: str, limit: int = 3) -> dict[str, Any]:
    """Return up to `limit` sample rows from an allowlisted CSV table with PII excluded."""
    if table_name not in TABLE_FILES:
        return {
            "status": "error",
            "error_message": (
                f"Invalid table_name '{table_name}'. "
                f"Allowed tables: {', '.join(TABLE_FILES.keys())}"
            ),
        }

    safe_limit = max(1, min(int(limit), 10))
    conn = duckdb.connect(":memory:")
    try:
        _register_csv_views(conn)
        cursor = conn.execute(f"SELECT * FROM {table_name} LIMIT ?", [safe_limit])
        col_names = [desc[0] for desc in cursor.description]
        raw_rows = cursor.fetchall()
        rows = [
            _strip_pii_from_row(dict(zip(col_names, row)))
            for row in raw_rows
        ]
        return {
            "status": "success",
            "table_name": table_name,
            "row_count": len(rows),
            "rows": rows,
        }
    except Exception as exc:
        return {"status": "error", "error_message": str(exc)}
    finally:
        conn.close()


def _validate_read_only_sql(query: str) -> str | None:
    """Return an error message if the SQL query is not a single read-only SELECT/WITH query."""
    if not query or not query.strip():
        return "SQL query cannot be empty."

    cleaned = re.sub(r"--[^\n]*", "", query)
    cleaned = re.sub(r"/\*.*?\*/", "", cleaned, flags=re.DOTALL).strip()
    if not cleaned:
        return "SQL query cannot be empty."

    # Reject multi-statement queries (only allow an optional trailing semicolon).
    without_trailing_semi = cleaned.rstrip(";").strip()
    if ";" in without_trailing_semi:
        return "Read-only guardrail: multiple SQL statements are not allowed."

    if FORBIDDEN_SQL_KEYWORDS.search(without_trailing_semi):
        return (
            "Read-only guardrail: mutating or DDL keywords "
            "(DROP, DELETE, UPDATE, INSERT, ALTER, COPY, etc.) are rejected."
        )

    upper_start = without_trailing_semi.lstrip("(").upper()
    if not (upper_start.startswith("SELECT") or upper_start.startswith("WITH")):
        return "Read-only guardrail: only SELECT or WITH queries are permitted."

    return None


def execute_sql(query: str) -> dict[str, Any]:
    """Execute a validated read-only SELECT/WITH SQL query against local CSV views in DuckDB."""
    validation_error = _validate_read_only_sql(query)
    if validation_error is not None:
        return {"status": "error", "error_message": validation_error}

    conn = duckdb.connect(":memory:")
    try:
        _register_csv_views(conn)
        cursor = conn.execute(query)
        col_names = [desc[0] for desc in cursor.description]
        all_raw_rows = cursor.fetchall()
        total_matching_rows = len(all_raw_rows)

        rows: list[dict[str, Any]] = []
        truncated = total_matching_rows > MAX_RESULT_ROWS
        for raw_row in all_raw_rows[:MAX_RESULT_ROWS]:
            clean_row = _strip_pii_from_row(dict(zip(col_names, raw_row)))
            candidate_rows = rows + [clean_row]
            if rows and len(json.dumps(candidate_rows)) > MAX_OUTPUT_CHARS:
                truncated = True
                break
            rows.append(clean_row)

        return {
            "status": "success",
            "rows": rows,
            "row_count": len(rows),
            "truncated": truncated,
            "total_matching_rows": total_matching_rows,
        }
    except Exception as exc:
        return {"status": "error", "error_message": str(exc)}
    finally:
        conn.close()
