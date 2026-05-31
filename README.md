# Vendor Payments Analytics (Text-to-SQL POC)

Ask natural-language questions about government vendor payments and get back
SQL-generated answers, scoped to your role. An LLM writes the SQL; deterministic
guards before and after it enforce safety and role-based access control (RBAC).

## Keys

Copy `.env.example` to `.env` and fill in:

| Key | Required | Purpose |
|-----|----------|---------|
| `OPENAI_API_KEY` | Yes | LLM calls (`gpt-4o-mini`) for intent + SQL generation. |
| `LANGSMITH_API_KEY` | No | Enables LangSmith tracing. |
| `LANGSMITH_TRACING` | No | `true`/`false`. Tracing only runs when the key is also set. |

## Run

```bash
python -m venv venv
venv\Scripts\activate            # Windows;  source venv/bin/activate on macOS/Linux
pip install -r requirements.txt

python scripts/migrate.py                # CSVs -> data/vendor_payments.db
python scripts/build_data_dictionary.py  # DB  -> data/data_dictionary.json + roles.json

streamlit run app/streamlit_app.py       # open the chat UI
```

Log in as one of the demo profiles (each maps to a role): `alice` (internal
finance), `bob`/`carol` (agency staff), `dave` (public), `eve` (oversight).

## Architecture

A question runs through a linear [LangGraph](https://github.com/langchain-ai/langgraph)
pipeline. Two LLM nodes (`intent`, `sql_writer`) are wrapped by deterministic
guard nodes — the LLM never has the final say on safety.

![System architecture](docs/architecture.svg)

### Nodes

| Node | Type | Role |
|------|------|------|
| `input_guard` | deterministic | Reject prompt injection, SQL structural attacks, oversized input. |
| `intent` | LLM | Parse question into structured intent (entities, aggregation, access flags). |
| `rbac` | deterministic | Deny early if the role can't access requested vendor / row-level data. |
| `schema_lookup` | deterministic | Resolve fuzzy agency/category names to canonical codes via MCP tools. |
| `sql_writer` | LLM | Write a single `SELECT`, with role rules baked into the prompt. |
| `sql_guard` | deterministic | Final SQL gate: SELECT-only, no forbidden keywords, RBAC backstop. |
| `executor` | deterministic | Run the query read-only; **self-correct** failed SQL (see below). |
| `response` | — | Log the completed query. |

### Control flow

- **Early-exit on denial.** After each node a router checks `state["denied"]`;
  any guard that objects short-circuits straight to the end. Denied queries are
  still logged.
- **Self-correcting executor.** A DB error feeds the failed SQL + error back to
  `sql_writer` (which re-passes `sql_guard`), up to 3 attempts. After that it
  returns *"Cannot complete task due to complexity."*
- **Defense in depth on RBAC.** `rbac` filters on LLM-extracted *intent* (early,
  cheap, friendly errors); `sql_guard` re-checks the actual *SQL* deterministically
  (the hard backstop the LLM can't fool).

### RBAC roles

| Role | Aggregate-only | Vendor names | Agency scope |
|------|----------------|--------------|--------------|
| `public` | yes | no | all |
| `oversight` | yes | no | all |
| `agency_staff` | no | yes | own agency only |
| `internal_finance` | no | yes | all |

### Logging

Every query (success or denial) is appended to a per-session JSONL file at
`logs/{YYYYMMDD}/{username}_{session_id}.jsonl`, including role, SQL, row count,
and token usage + estimated cost.
