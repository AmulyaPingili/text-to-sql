import sys
import uuid
from pathlib import Path
import pandas as pd
import streamlit as st

# Ensure project root is on path regardless of CWD when streamlit is invoked
_PROJECT_ROOT = str(Path(__file__).parent.parent)
if _PROJECT_ROOT not in sys.path:
    sys.path.insert(0, _PROJECT_ROOT)

st.set_page_config(page_title="Vendor Payments Analytics", layout="wide")

# ---------------------------------------------------------------------------
# Mock users and role metadata
# ---------------------------------------------------------------------------

USERS = {
    "alice": {"display": "Alice — Internal Finance", "role": "internal_finance", "agency_id": None},
    "bob":   {"display": "Bob — Health Care Authority (Agency Staff)", "role": "agency_staff", "agency_id": 107},
    "carol": {"display": "Carol — Ecology Dept (Agency Staff)", "role": "agency_staff", "agency_id": 461},
    "dave":  {"display": "Dave — Public Researcher", "role": "public", "agency_id": None},
    "eve":   {"display": "Eve — Policy Analyst (Oversight)", "role": "oversight", "agency_id": None},
}

ROLE_DESCRIPTIONS = {
    "internal_finance": "Full access across all agencies including vendor detail.",
    "agency_staff":     "Full detail for your agency only.",
    "public":           "Aggregate summaries only. No vendor names.",
    "oversight":        "Aggregate analysis across agencies. No vendor names.",
}

ROLE_COLORS = {
    "internal_finance": "#d32f2f",  # red
    "agency_staff":     "#2e7d32",  # green
    "public":           "#1565c0",  # blue
    "oversight":        "#6a1b9a",  # purple
}

# ---------------------------------------------------------------------------
# Session state initialisation
# ---------------------------------------------------------------------------

if "logged_in" not in st.session_state:
    st.session_state.logged_in = False
if "username" not in st.session_state:
    st.session_state.username = ""
if "messages" not in st.session_state:
    st.session_state.messages = []
if "show_sql" not in st.session_state:
    st.session_state.show_sql = False
if "session_id" not in st.session_state:
    st.session_state.session_id = ""

# ---------------------------------------------------------------------------
# Helper: import graph (lazy, so the app loads even if graph isn't ready yet)
# ---------------------------------------------------------------------------

@st.cache_resource
def _load_run_graph():
    """Import and cache run_graph. Raises on failure so Streamlit shows the error."""
    from app.graph import run_graph  # noqa: PLC0415
    return run_graph

# ---------------------------------------------------------------------------
# Helper: render a single assistant result inside a chat bubble
# ---------------------------------------------------------------------------

def _render_result(result: dict, show_sql: bool) -> None:
    if result.get("denied"):
        st.warning(result.get("error", "Access denied."))
    elif result.get("results") is not None:
        rows = result["results"].get("rows", [])
        columns = result["results"].get("columns", [])
        if rows:
            df = pd.DataFrame(rows, columns=columns)
            st.dataframe(df, use_container_width=True)
        else:
            st.info("No results found for this query.")
    elif result.get("error"):
        st.error(result["error"])

    if show_sql and result.get("sql"):
        with st.expander("View SQL"):
            st.code(result["sql"], language="sql")

# ---------------------------------------------------------------------------
# Login page
# ---------------------------------------------------------------------------

def _login_page() -> None:
    st.title("Vendor Payments Analytics")
    st.subheader("Select your profile to continue")

    display_names = {username: info["display"] for username, info in USERS.items()}
    usernames = list(display_names.keys())

    selected_username = st.selectbox(
        "Profile",
        options=usernames,
        format_func=lambda u: display_names[u],
    )

    if st.button("Login"):
        st.session_state.logged_in = True
        st.session_state.username = selected_username
        st.session_state.messages = []
        st.session_state.session_id = uuid.uuid4().hex[:12]
        st.rerun()

# ---------------------------------------------------------------------------
# Main chat page
# ---------------------------------------------------------------------------

def _main_page() -> None:
    username = st.session_state.username
    user_info = USERS[username]
    role = user_info["role"]
    color = ROLE_COLORS.get(role, "#555555")
    role_desc = ROLE_DESCRIPTIONS.get(role, "")

    # --- Sidebar ---
    with st.sidebar:
        st.markdown(f"**{user_info['display']}**")
        st.markdown(
            f'<span style="background:{color};color:white;padding:2px 8px;'
            f'border-radius:4px;font-size:12px">{role}</span>',
            unsafe_allow_html=True,
        )
        st.caption(role_desc)
        st.divider()

        show_sql = st.checkbox("Show SQL", value=st.session_state.show_sql)
        st.session_state.show_sql = show_sql

        st.divider()

        if st.button("Logout"):
            for key in list(st.session_state.keys()):
                del st.session_state[key]
            st.rerun()

    # --- Main area ---
    st.title("Vendor Payments Analytics")

    # Replay chat history
    for entry in st.session_state.messages:
        with st.chat_message("user"):
            st.write(entry["question"])
        with st.chat_message("assistant"):
            _render_result(entry["result"], st.session_state.show_sql)

    # New question input
    question = st.chat_input("Ask a question about vendor payments...")
    if question:
        try:
            run_graph = _load_run_graph()
        except Exception as exc:
            st.error(f"Graph failed to load: {exc}")
            return

        with st.spinner("Thinking..."):
            try:
                result = run_graph({
                    "question": question,
                    "role": user_info["role"],
                    "agency_id": user_info.get("agency_id"),
                    "username": username,
                    "show_sql": st.session_state.show_sql,
                    "intent": None,
                    "schema_context": None,
                    "sql": None,
                    "results": None,
                    "error": None,
                    "denial_reason": None,
                    "denied": False,
                    "session_id": st.session_state.session_id,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "attempt": 0,
                    "sql_error": None,
                })
            except Exception as exc:
                st.exception(exc)
                return

        st.session_state.messages.append({"question": question, "result": result})
        st.rerun()

# ---------------------------------------------------------------------------
# Router
# ---------------------------------------------------------------------------

if st.session_state.logged_in:
    _main_page()
else:
    _login_page()
