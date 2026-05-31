"""
rbac.py — Deterministic role-based access control node.
"""

from app.state import GraphState

ROLE_PERMISSIONS = {
    "public":           {"agg_only": True,  "allow_vendor": False, "allow_subcategory_filter": False, "agency_scope": "all"},
    "oversight":        {"agg_only": True,  "allow_vendor": False, "allow_subcategory_filter": True,  "agency_scope": "all"},
    "agency_staff":     {"agg_only": False, "allow_vendor": True,  "allow_subcategory_filter": True,  "agency_scope": "own"},
    "internal_finance": {"agg_only": False, "allow_vendor": True,  "allow_subcategory_filter": True,  "agency_scope": "all"},
}


def _deny(state: GraphState, user_msg: str, reason: str) -> GraphState:
    return {**state, "denied": True, "error": user_msg, "denial_reason": f"rbac: {reason}"}


def rbac_node(state: GraphState) -> GraphState:
    role = state.get("role", "public")
    intent = state.get("intent", {}) or {}

    perms = ROLE_PERMISSIONS.get(role, ROLE_PERMISSIONS["public"])

    if intent.get("needs_vendor") and not perms["allow_vendor"]:
        return _deny(
            state,
            "Your role does not permit access to individual vendor information.",
            f"role={role} requested vendor access",
        )

    if intent.get("needs_row_level") and perms["agg_only"]:
        return _deny(
            state,
            "Your role only permits aggregate summaries, not row-level data.",
            f"role={role} requested row-level data",
        )

    return state
