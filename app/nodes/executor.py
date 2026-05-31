"""
executor.py — Deterministic SQL execution node.

Opens vendor_payments.db in read-only mode and executes the
generated SQL query, returning up to 1000 rows.
"""

import sqlite3

from app.state import GraphState

DB_PATH = r"D:\text-to-sql\data\vendor_payments.db"
ROW_LIMIT = 200
MAX_ATTEMPTS = 3
_DENY_MESSAGE = "Cannot complete task due to complexity."


def executor_node(state: GraphState) -> GraphState:
    sql = state.get("sql", "")

    try:
        # Open in read-only mode via URI
        uri = f"file:{DB_PATH}?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
        try:
            # Set a busy timeout so we don't hang indefinitely
            conn.execute("PRAGMA busy_timeout = 10000")

            cursor = conn.execute(sql)
            columns = [col[0] for col in cursor.description]
            rows = cursor.fetchmany(ROW_LIMIT)
        finally:
            conn.close()

        return {
            **state,
            "results": {
                "columns": columns,
                "rows": [list(row) for row in rows],
            },
            "sql_error": None,
        }

    except Exception as exc:
        # Self-correct: feed the error back to sql_writer until MAX_ATTEMPTS.
        if state.get("attempt", 1) >= MAX_ATTEMPTS:
            return {
                **state,
                "denied": True,
                "error": _DENY_MESSAGE,
                "denial_reason": f"executor: failed after {MAX_ATTEMPTS} attempts — {exc}",
            }
        return {**state, "sql_error": str(exc)}
