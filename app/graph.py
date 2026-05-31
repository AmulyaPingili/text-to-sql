"""
graph.py — LangGraph pipeline assembly.

Builds a StateGraph that routes questions through:
  input_guard → intent → rbac → schema_lookup → sql_writer
  → sql_guard → executor → response

After every node, if state["denied"] is True the graph exits early via END.
"""

import os

from pathlib import Path

from dotenv import load_dotenv
from langgraph.graph import END, StateGraph

load_dotenv(Path(__file__).parent.parent / ".env")

# Enable LangSmith tracing when key is present
if os.getenv("LANGSMITH_API_KEY"):
    os.environ.setdefault("LANGSMITH_TRACING", os.getenv("LANGSMITH_TRACING", "true"))
    os.environ.setdefault("LANGSMITH_PROJECT", "text-to-sql-poc")

from app.nodes.executor import executor_node
from app.nodes.input_guard import input_guard_node
from app.nodes.intent import intent_node
from app.nodes.rbac import rbac_node
from app.nodes.response import response_node
from app.nodes.schema_lookup import schema_lookup_node
from app.nodes.sql_guard import sql_guard_node
from app.nodes.sql_writer import sql_writer_node
from app.state import GraphState

# ---------------------------------------------------------------------------
# Helper: conditional edge factory
# ---------------------------------------------------------------------------

def _make_deny_router(next_node: str):
    """Return a router function that goes to END on denial, else to next_node."""

    def _router(state: GraphState) -> str:
        if state.get("denied"):
            return END
        return next_node

    _router.__name__ = f"router_to_{next_node}"
    return _router


# ---------------------------------------------------------------------------
# Graph construction
# ---------------------------------------------------------------------------

_builder = StateGraph(GraphState)

# Register nodes
_builder.add_node("input_guard",   input_guard_node)
_builder.add_node("intent",        intent_node)
_builder.add_node("rbac",          rbac_node)
_builder.add_node("schema_lookup", schema_lookup_node)
_builder.add_node("sql_writer",    sql_writer_node)
_builder.add_node("sql_guard",     sql_guard_node)
_builder.add_node("executor",      executor_node)
_builder.add_node("response",      response_node)

# Entry point
_builder.set_entry_point("input_guard")

# Linear flow with early-exit on denial after each node
_pipeline = [
    ("input_guard",   "intent"),
    ("intent",        "rbac"),
    ("rbac",          "schema_lookup"),
    ("schema_lookup", "sql_writer"),
    ("sql_writer",    "sql_guard"),
    ("sql_guard",     "executor"),
]

for current_node, next_node in _pipeline:
    _builder.add_conditional_edges(
        current_node,
        _make_deny_router(next_node),
        {next_node: next_node, END: END},
    )


# executor has its own router: self-correct loop on DB error
def _executor_router(state: GraphState) -> str:
    """Success -> response; DB error with tries left -> sql_writer; denied -> END."""
    if state.get("denied"):
        return END
    if state.get("results") is not None:
        return "response"
    return "sql_writer"  # regenerate SQL with the error fed back


_builder.add_conditional_edges(
    "executor",
    _executor_router,
    {"response": "response", "sql_writer": "sql_writer", END: END},
)

# Terminal node goes straight to END
_builder.add_edge("response", END)

# Compile once at module load; callers use run_graph()
_compiled = _builder.compile()


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------

def run_graph(inputs: dict) -> dict:
    """Invoke the compiled pipeline and return the final state dict."""
    from app.query_logger import log_query
    result = _compiled.invoke(inputs)
    # response_node logs successful completions; log here for early-exit denials
    if result.get("denied"):
        log_query(result)
    return result
