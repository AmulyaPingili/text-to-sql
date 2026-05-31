# AI Interaction Log

For each significant interaction: what I asked, what the AI gave, and what I
kept, changed, or rejected — with the reasoning behind each decision. Drawn from
the full set of Claude Code sessions on this project.

---

## Design phase (before any code)

### 1 — Held the AI back from building
- **Asked:** I shared my plan for a role-based text-to-analytics system and the
  data shape.
- **Gave:** The AI started moving toward implementation.
- **Rejected:** "I did not give you permission to build yet." I made it stop and
  evaluate the agentic architecture and design the data dictionary *first*,
  arguing this reduces rework later. Build only began once the design was settled.

### 2 — Stack selection, and rejecting the API layer
- **Asked:** Which components do we actually need? I named the stack (OpenAI,
  LangGraph, LangSmith if free, FastMCP *or* custom "whichever is lighter",
  SQLite, Streamlit).
- **Gave:** A design that included a FastAPI backend.
- **Rejected / changed:** "Do we need an API if we're just doing a mock? I feel
  it's redundant." I cut the API layer — Streamlit calls the graph directly.
  *(Verifiable: there is no API server; `streamlit_app.py` calls `run_graph()`.)*
- **Kept (as a hard rule):** "No data should touch the LLM call." This shaped the
  MCP design — it returns codes/metadata and resolved entity mappings, never raw
  rows. *(Verifiable: `schema_lookup` + `mcp_server` resolve names to codes; the
  LLM prompt gets schema, not data.)*

### 3 — Roles: overrode the AI's grouping
- **Asked:** Proposed example users (policy analyst, journalist, city
  councilmember) and asked the AI to suggest more and group them.
- **Gave:** A proposed grouping that merged some roles.
- **Changed:** "Let public and oversight differ — the current grouping works
  fine." I kept four distinct roles. *(Verifiable: `public` vs `oversight` differ
  on `allow_subcategory_filter` in `rbac.py`/`roles.json`.)*

---

## Build phase

### 4 — Guardrails, retries, row limit
- **Asked:** Add prompt-injection guardrails, LLM-call retries, and explicit
  decisions on defaults.
- **Gave:** Proposals for each.
- **Kept / changed:**
  - "Hard reject" on unsafe SQL → deterministic `sql_guard`.
  - Retries on LLM calls → tenacity (3 attempts) in `intent`/`sql_writer`.
  - "Limit rows to 200 by default until explicitly stated." I overrode the larger
    default. *(Verifiable: `ROW_LIMIT = 200` in `executor.py`.)*

### 5 — Pushed back when guardrails were too tight (key disagreement)
- **Asked:** "What does this city spend the most money on — why can I not ask
  this?" and later "why can't internal_finance ask: List all transactions over
  $1M in FY2023?" — both were being denied.
- **Gave:** The AI had layered topic/relevance filtering that produced false
  positives on legitimate questions.
- **Rejected / changed:** I rejected the over-tight filtering and told it to
  "broaden the question space" and "let loose of the constraints." Result:
  `input_guard` now blocks only injection/SQL-structural attacks, not topic — the
  RBAC + SQL guard are the real safety nets. *(Verifiable: the comment block in
  `input_guard.py` explicitly says topic relevance is NOT checked here.)*

### 6 — Per-session logging
- **Asked:** "First write log per session." Add debugging + user query logging.
- **Gave:** A single shared log proposal.
- **Changed:** I required one file per login session.
  *(Verifiable: `logs/{YYYYMMDD}/{username}_{session_id}.jsonl`.)*

---

## Refinement phase (most recent session)

### 7 — Token + cost logging: rejected a separate module
- **Asked:** Add input/output tokens and cost to the logs.
- **Gave:** First proposal created a *separate* `app/llm_usage.py` helper module.
- **Rejected / changed:** I stopped the edit mid-flight — "do not make it
  separately." It deleted the module, kept token capture in the two LLM nodes, and
  moved pricing + cost calculation into `query_logger.py`.

### 8 — RBAC question: understanding over change
- **Asked:** Why deny at `rbac` when `sql_guard` already enforces RBAC — then
  clarified I meant why check `denied` after *every* node.
- **Gave:** Defense-in-depth reasoning (`rbac` filters LLM *intent* early/cheaply;
  `sql_guard` re-checks actual *SQL* deterministically; row-level check lives only
  in `rbac`; the per-node deny-router is a uniform escape hatch). It offered a
  refactor to fold aggregate-only enforcement into `sql_guard`.
- **Agreed / declined:** Agreed with the reasoning; declined the refactor — the
  separation is intentional, so I left the architecture unchanged.

### 9 — Self-correcting executor
- **Asked:** On DB error, retry 1–3 times with self-correction; if still failing,
  return "cannot complete task due to complexity."
- **Gave:** A bounded loop — `executor` feeds the failed SQL + error back to
  `sql_writer` (re-passing `sql_guard`), max 3 attempts, then the exact deny
  message. Token/cost accumulates across retries.
- **Kept:** Accepted as implemented.


