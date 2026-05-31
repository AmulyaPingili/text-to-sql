"""
schema_lookup.py — Resolves entity names and retrieves column metadata.

Calls MCP server functions in-process to enrich the pipeline with
canonical agency codes, category names, and schema hints.

If app.mcp_server is not yet available (built in parallel), the node
degrades gracefully and returns an empty schema_context.
"""

import logging

from app.state import GraphState

logger = logging.getLogger(__name__)


def schema_lookup_node(state: GraphState) -> GraphState:
    intent = state.get("intent", {}) or {}
    entities = intent.get("entities", {}) or {}

    try:
        from app.mcp_server import (  # noqa: PLC0415
            get_column_metadata,
            resolve_agency,
            resolve_category,
            resolve_subcategory,
        )

        resolved_agencies = [
            resolve_agency(name)
            for name in (entities.get("agencies") or [])
        ]
        resolved_categories = [
            resolve_category(name)
            for name in (entities.get("categories") or [])
        ]
        resolved_subcategories = [
            resolve_subcategory(name)
            for name in (entities.get("subcategories") or [])
        ]
        column_metadata = get_column_metadata()

        schema_context = {
            "resolved_agencies": resolved_agencies,
            "resolved_categories": resolved_categories,
            "resolved_subcategories": resolved_subcategories,
            "column_metadata": column_metadata,
        }

    except ImportError:
        logger.warning(
            "app.mcp_server not found — schema_lookup running in degraded mode "
            "(no entity resolution). This is expected if mcp_server is not yet built."
        )
        schema_context = {
            "resolved_agencies": [],
            "resolved_categories": [],
            "resolved_subcategories": [],
            "column_metadata": {},
        }
    except Exception as exc:
        logger.warning("schema_lookup failed with unexpected error: %s", exc)
        schema_context = {
            "resolved_agencies": [],
            "resolved_categories": [],
            "resolved_subcategories": [],
            "column_metadata": {},
        }

    return {**state, "schema_context": schema_context}
