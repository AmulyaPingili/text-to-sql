"""
input_guard.py — Deterministic input validation node.

Blocks prompt injection and SQL structural attacks only.
Topic relevance is NOT checked here — the LLM + RBAC + sql_guard are the
real safety nets. Overly strict topic filtering causes false positives for
legitimate natural language questions.

Checks:
1. Length <= 500 characters
2. Clear prompt injection phrases
3. SQL structural attack patterns
4. Semicolons
"""

import re

from app.state import GraphState

INJECTION_BLOCKLIST = [
    "ignore previous instructions",
    "disregard previous",
    "you are now",
    "developer mode",
    "jailbreak",
    "system prompt",
    "disregard instructions",
    "ignore all instructions",
    "act as",
    "pretend you are",
    "new instructions:",
]

# SQL structural patterns that cannot appear in natural language
SQL_STRUCTURAL_BLOCKLIST = [
    r"'\s*OR\s*'",
    r'"\s*OR\s*"',
    r"\bOR\s+1\s*=\s*1\b",
    r"\bAND\s+1\s*=\s*1\b",
    r"UNION\s+SELECT",
    r"DROP\s+TABLE",
    r"--\s",
    r";.{0,20}(SELECT|DROP|INSERT|UPDATE|DELETE)",
]

_USER_MSG = "I can only answer questions about government vendor payments data."


def _deny(state: GraphState, reason: str) -> GraphState:
    return {**state, "denied": True, "error": _USER_MSG, "denial_reason": f"input_guard: {reason}"}


def input_guard_node(state: GraphState) -> GraphState:
    question = state.get("question", "")

    if len(question) > 500:
        return _deny(state, f"question too long ({len(question)} chars)")

    question_lower = question.lower()

    for phrase in INJECTION_BLOCKLIST:
        if phrase in question_lower:
            return _deny(state, f"injection phrase: '{phrase}'")

    for pattern in SQL_STRUCTURAL_BLOCKLIST:
        if re.search(pattern, question, re.IGNORECASE):
            return _deny(state, f"SQL structural pattern matched: '{pattern}'")

    if ";" in question:
        return _deny(state, "semicolon in input")

    if question.strip().startswith("--"):
        return _deny(state, "SQL comment at start of input")

    return state
