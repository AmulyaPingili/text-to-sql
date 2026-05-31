from typing import TypedDict, Optional, Dict, Any


class GraphState(TypedDict):
    question: str
    role: str                        # public | oversight | agency_staff | internal_finance
    agency_id: Optional[int]         # only for agency_staff
    username: str
    show_sql: bool
    intent: Optional[Dict[str, Any]]
    schema_context: Optional[Dict[str, Any]]
    sql: Optional[str]
    results: Optional[Dict[str, Any]]  # {"columns": [...], "rows": [[...]]}
    error: Optional[str]               # user-facing message only
    denial_reason: Optional[str]       # internal: which check failed (logged, never shown to user)
    denied: bool
    session_id: Optional[str]          # set at login, scopes the log file
    input_tokens: int                  # cumulative prompt tokens across LLM nodes
    output_tokens: int                 # cumulative completion tokens across LLM nodes
    attempt: int                       # SQL generation attempts (self-correct loop)
    sql_error: Optional[str]           # internal: DB error fed back to sql_writer
