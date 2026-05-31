"""
sql_writer.py — LLM-based SQL generation node.

Uses gpt-4o-mini to write a safe SELECT query against vendor_payments.
The system prompt is built dynamically from schema context and RBAC constraints.
Retries up to 3 times with exponential backoff via tenacity.
"""

import os
import re
from pathlib import Path

from dotenv import load_dotenv
from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

from app.state import GraphState

load_dotenv(Path(__file__).parent.parent.parent / ".env")

_DENY_MESSAGE = "I was unable to generate a safe query for that request."

# Brief schema summary injected into every system prompt
_TABLE_SCHEMA = """Table: vendor_payments
Columns:
  - Bien       TEXT    Budget biennium (always '2021-23'; ignore in queries)
  - FY         INT     Fiscal year (2022 or 2023)
  - FMonth     INT     Sequential fiscal month 1-24 (1=Jan-2022, 24=Dec-2023)
  - Agy        INT     Numeric agency code (102 distinct values)
  - Agency     TEXT    Full agency name (use TRIM(); prefer Agy for filters)
  - Object     TEXT    Single-letter spending category code (C/E/F/G/J/N/P/S/T)
  - Category   TEXT    Human-readable category name (use TRIM())
  - Subobj     TEXT    Two-char sub-category code (first char = Object)
  - SubCategory TEXT   Human-readable sub-category name (use TRIM())
  - Vendor     TEXT    Vendor name (high cardinality; use LIKE; use TRIM(); SENSITIVE)
  - Amount     FLOAT   Payment in USD (can be negative = refund)

Query tips:
  - Always TRIM() text columns in WHERE clauses.
  - Use Agy integer filter (not Agency text) for performance.
  - Negative Amount rows are refunds — use WHERE Amount > 0 to exclude unless asked.
  - FMonth 1=Jan-2022 … 12=Dec-2022, 13=Jan-2023 … 24=Dec-2023.
  - Use SUM(Amount) for totals, AVG(Amount) for averages, COUNT(*) for transactions.
"""

_ROLE_RULES = {
    "public": (
        "RULE: Do NOT include Vendor in SELECT or WHERE. "
        "Query MUST use GROUP BY with SUM, COUNT, or AVG."
    ),
    "oversight": (
        "RULE: Do NOT include Vendor in SELECT or WHERE. "
        "Query MUST use GROUP BY with SUM, COUNT, or AVG."
    ),
    "agency_staff": None,      # agency_id WHERE clause injected dynamically below
    "internal_finance": None,  # no extra rules
}


def _build_system_prompt(
    role: str,
    agency_id: int | None,
    schema_context: dict | None,
) -> str:
    parts = [_TABLE_SCHEMA]

    # Resolved entity context
    ctx = schema_context or {}
    resolved_agencies = ctx.get("resolved_agencies") or []
    resolved_categories = ctx.get("resolved_categories") or []
    resolved_subcategories = ctx.get("resolved_subcategories") or []

    if resolved_agencies:
        parts.append("Resolved agency mappings (use Agy integer for filters):")
        for r in resolved_agencies:
            if r:
                parts.append(f"  {r}")

    if resolved_categories:
        parts.append("Resolved category mappings:")
        for r in resolved_categories:
            if r:
                parts.append(f"  {r}")

    if resolved_subcategories:
        parts.append("Resolved sub-category mappings:")
        for r in resolved_subcategories:
            if r:
                parts.append(f"  {r}")

    # RBAC rules
    rule = _ROLE_RULES.get(role)
    if rule:
        parts.append(rule)

    if role == "agency_staff" and agency_id is not None:
        parts.append(f"RULE: Query MUST include WHERE Agy = {agency_id}.")

    parts.append(
        "Output ONLY the raw SQL query. "
        "No markdown, no code blocks, no explanation. Single SELECT statement."
    )

    return "\n".join(parts)


def _strip_markdown(text: str) -> str:
    """Remove markdown code fences, trailing semicolons, and surrounding whitespace."""
    text = text.strip()
    text = re.sub(r"^```[a-z]*\s*", "", text, flags=re.IGNORECASE)
    text = re.sub(r"\s*```\s*$", "", text)
    text = text.strip().rstrip(";").strip()
    return text


def _call_llm(client: OpenAI, system_prompt: str, user_message: str) -> str:
    @retry(
        stop=stop_after_attempt(3),
        wait=wait_exponential(multiplier=1, min=1, max=4),
        reraise=True,
    )
    def _attempt() -> str:
        response = client.chat.completions.create(
            model="gpt-4o-mini",
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": user_message},
            ],
            temperature=0,
        )
        raw = response.choices[0].message.content
        return _strip_markdown(raw), response.usage

    return _attempt()


def sql_writer_node(state: GraphState) -> GraphState:
    api_key = os.getenv("OPENAI_API_KEY")
    client = OpenAI(api_key=api_key)

    role = state.get("role", "public")
    agency_id = state.get("agency_id")
    schema_context = state.get("schema_context") or {}
    question = state["question"]

    system_prompt = _build_system_prompt(role, agency_id, schema_context)
    user_message = f"Write a SQL query to answer: {question}"

    # Self-correct: if a previous attempt failed at the DB, show it the error.
    prev_sql = state.get("sql")
    prev_error = state.get("sql_error")
    if prev_sql and prev_error:
        user_message += (
            f"\n\nYour previous query failed:\n{prev_sql}\n"
            f"Error: {prev_error}\nFix the query."
        )

    try:
        sql, usage = _call_llm(client, system_prompt, user_message)
        return {
            **state,
            "sql": sql,
            "attempt": state.get("attempt", 0) + 1,
            "input_tokens": state.get("input_tokens", 0) + (getattr(usage, "prompt_tokens", 0) or 0),
            "output_tokens": state.get("output_tokens", 0) + (getattr(usage, "completion_tokens", 0) or 0),
        }
    except Exception as exc:
        return {**state, "denied": True, "error": _DENY_MESSAGE, "denial_reason": f"sql_writer: LLM retries exhausted — {exc}"}
