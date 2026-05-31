"""
sql_guard.py — Deterministic SQL safety validation node.

Hard-rejects SQL that fails structural or RBAC safety checks.
Allows CTEs (WITH ... SELECT ...) in addition to bare SELECT.
"""

import re

from app.state import GraphState

_USER_MSG = "Your question requires a query type that isn't supported. Try asking for totals, averages, or counts by category or agency."

_FORBIDDEN_KEYWORDS = [
    "DROP", "INSERT", "UPDATE", "DELETE",
    "ATTACH", "PRAGMA", "CREATE", "ALTER",
    "TRUNCATE", "EXEC", "EXECUTE",
]


def _contains_whole_word(text: str, word: str) -> bool:
    return bool(re.search(r"\b" + re.escape(word) + r"\b", text, re.IGNORECASE))


def _deny(state: GraphState, reason: str) -> GraphState:
    return {**state, "denied": True, "error": _USER_MSG, "denial_reason": f"sql_guard: {reason}"}


def sql_guard_node(state: GraphState) -> GraphState:
    sql = (state.get("sql") or "").strip()
    role = state.get("role", "public")

    # 1. Must start with SELECT or WITH (CTEs allowed)
    if not re.match(r"^\s*(SELECT|WITH)\b", sql, re.IGNORECASE):
        return _deny(state, f"SQL does not start with SELECT or WITH: '{sql[:60]}'")

    # 2. No semicolons
    if ";" in sql:
        return _deny(state, "semicolon found in SQL")

    # 3. Forbidden keywords
    for keyword in _FORBIDDEN_KEYWORDS:
        if _contains_whole_word(sql, keyword):
            return _deny(state, f"forbidden keyword: {keyword}")

    # 4. Must reference vendor_payments
    if "vendor_payments" not in sql.lower():
        return _deny(state, "SQL does not reference vendor_payments table")

    # 5. RBAC: public and oversight must not access Vendor column
    if role in ("public", "oversight"):
        if _contains_whole_word(sql, "Vendor"):
            return _deny(state, f"role={role} SQL contains Vendor column")

    return state
