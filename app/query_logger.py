"""
query_logger.py — Per-session JSONL query log.

Each login session gets its own file:
  logs/{YYYYMMDD}/{username}_{session_id}.jsonl
"""

import json
import logging
import os
from datetime import datetime, timezone
from pathlib import Path

from app.state import GraphState

_LOG_ROOT = Path(__file__).parent.parent / "logs"

# USD per 1,000,000 tokens for the model used by the LLM nodes (gpt-4o-mini).
# Update if the model or pricing changes.
_INPUT_COST_PER_1M = 0.15
_OUTPUT_COST_PER_1M = 0.60


def _estimate_cost(input_tokens: int, output_tokens: int) -> float:
    return round(
        (input_tokens / 1_000_000) * _INPUT_COST_PER_1M
        + (output_tokens / 1_000_000) * _OUTPUT_COST_PER_1M,
        6,
    )


_logger = logging.getLogger("text_to_sql")
if not _logger.handlers:
    logging.basicConfig(
        level=logging.DEBUG if os.getenv("DEBUG") else logging.INFO,
        format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    )


def _session_log_path(username: str, session_id: str) -> Path:
    date_str = datetime.now(timezone.utc).strftime("%Y%m%d")
    session_dir = _LOG_ROOT / date_str
    session_dir.mkdir(parents=True, exist_ok=True)
    safe_user = (username or "unknown").replace("/", "_")
    safe_sid = (session_id or "nosession")[:12]
    return session_dir / f"{safe_user}_{safe_sid}.jsonl"


def log_query(state: GraphState) -> None:
    username = state.get("username") or "unknown"
    session_id = state.get("session_id") or "nosession"
    results = state.get("results") or {}
    row_count = len(results.get("rows", [])) if not state.get("denied") else 0

    input_tokens = state.get("input_tokens", 0) or 0
    output_tokens = state.get("output_tokens", 0) or 0
    cost_usd = _estimate_cost(input_tokens, output_tokens)

    record = {
        "ts": datetime.now(timezone.utc).isoformat(),
        "session_id": session_id,
        "username": username,
        "role": state.get("role"),
        "agency_id": state.get("agency_id"),
        "question": state.get("question"),
        "denied": state.get("denied", False),
        "error": state.get("error"),
        "denial_reason": state.get("denial_reason"),
        "sql": state.get("sql") if not state.get("denied") else None,
        "row_count": row_count,
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cost_usd": cost_usd,
    }

    log_path = _session_log_path(username, session_id)
    try:
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(json.dumps(record) + "\n")
    except OSError as exc:
        _logger.warning("Could not write query log: %s", exc)

    status = "DENIED" if record["denied"] else f"{row_count} rows"
    _logger.info(
        "query | user=%s role=%s status=%s tokens=%d/%d cost=$%.6f | %s",
        username, record["role"], status, input_tokens, output_tokens, cost_usd, record["question"],
    )
    if record["denied"]:
        _logger.debug("denial reason: %s", record.get("denial_reason") or record["error"])
    elif record["sql"]:
        _logger.debug("sql: %s", record["sql"])
