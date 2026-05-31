"""
FastMCP schema lookup server for vendor-payments analytics POC.

Loads all lookup data from SQLite once at module import time and caches in
memory so tool calls never hit the database.  The module is importable as a
plain library (functions are regular Python callables) *and* runnable as a
standalone MCP server via ``python mcp_server.py``.
"""

from __future__ import annotations

import json
import os
import sqlite3
from typing import Any

from fastmcp import FastMCP
from rapidfuzz import fuzz, process as rfprocess

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------
_DB_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "vendor_payments.db")
_DICT_PATH = os.path.join(os.path.dirname(__file__), "..", "data", "data_dictionary.json")

_FUZZY_LIMIT = 3
_FUZZY_CUTOFF = 50

# ---------------------------------------------------------------------------
# Module-level caches (populated once at import time)
# ---------------------------------------------------------------------------

# agencies: list of {"agy_code": int, "agency_name": str}
_AGENCIES: list[dict[str, Any]] = []
# name -> index into _AGENCIES  (for fast lookup by stripped name)
_AGENCY_NAME_MAP: dict[str, int] = {}
# agy_code -> index
_AGENCY_CODE_MAP: dict[int, int] = {}
# list of stripped names in the same order as _AGENCIES (for rapidfuzz)
_AGENCY_NAMES: list[str] = []

# categories: list of {"object_code": str, "category_name": str,
#                       "subcategories": [{"subobj_code": str, "subcategory_name": str}]}
_CATEGORIES: list[dict[str, Any]] = []
_CATEGORY_NAMES: list[str] = []

# subcategories: list of {"subobj_code": str, "subcategory_name": str,
#                          "parent_object_code": str, "parent_category": str}
_SUBCATEGORIES: list[dict[str, Any]] = []
_SUBCATEGORY_NAMES: list[str] = []

# data dictionary (lazy-loaded on first call to get_column_metadata)
_DATA_DICT: dict | None = None


def _load_cache() -> None:
    """Load all lookup tables from SQLite into module-level caches."""
    conn = sqlite3.connect(_DB_PATH)
    conn.row_factory = sqlite3.Row
    cur = conn.cursor()

    # --- agencies ---
    cur.execute(
        "SELECT DISTINCT Agy, TRIM(Agency) AS Agency "
        "FROM vendor_payments "
        "ORDER BY Agy"
    )
    for row in cur.fetchall():
        idx = len(_AGENCIES)
        entry = {"agy_code": int(row["Agy"]), "agency_name": row["Agency"]}
        _AGENCIES.append(entry)
        _AGENCY_NAME_MAP[row["Agency"]] = idx
        _AGENCY_CODE_MAP[int(row["Agy"])] = idx
        _AGENCY_NAMES.append(row["Agency"])

    # --- categories + subcategories ---
    cur.execute(
        "SELECT DISTINCT TRIM(Object) AS Object, TRIM(Category) AS Category "
        "FROM vendor_payments "
        "ORDER BY Object"
    )
    obj_rows = cur.fetchall()

    for obj_row in obj_rows:
        object_code = obj_row["Object"]
        category_name = obj_row["Category"]

        # subcategories that belong to this category
        cur.execute(
            "SELECT DISTINCT TRIM(Subobj) AS Subobj, TRIM(SubCategory) AS SubCategory "
            "FROM vendor_payments "
            "WHERE TRIM(Object) = ? "
            "ORDER BY Subobj",
            (object_code,),
        )
        subs = [
            {"subobj_code": r["Subobj"], "subcategory_name": r["SubCategory"]}
            for r in cur.fetchall()
        ]

        cat_entry = {
            "object_code": object_code,
            "category_name": category_name,
            "subcategories": subs,
        }
        _CATEGORIES.append(cat_entry)
        _CATEGORY_NAMES.append(category_name)

        for sub in subs:
            sub_entry = {
                "subobj_code": sub["subobj_code"],
                "subcategory_name": sub["subcategory_name"],
                "parent_object_code": object_code,
                "parent_category": category_name,
            }
            _SUBCATEGORIES.append(sub_entry)
            _SUBCATEGORY_NAMES.append(sub["subcategory_name"])

    conn.close()


# Populate caches at import time
_load_cache()

# ---------------------------------------------------------------------------
# FastMCP app
# ---------------------------------------------------------------------------
mcp = FastMCP("vendor-payments-schema")


# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------

def _fuzzy_extract(query: str, choices: list[str]) -> list[tuple[str, float, int]]:
    """Return up to _FUZZY_LIMIT matches from *choices* for *query*."""
    return rfprocess.extract(
        query,
        choices,
        scorer=fuzz.WRatio,
        limit=_FUZZY_LIMIT,
        score_cutoff=_FUZZY_CUTOFF,
    )


# ---------------------------------------------------------------------------
# Tool 1 – resolve_agency
# ---------------------------------------------------------------------------

@mcp.tool()
def resolve_agency(name: str) -> list[dict[str, Any]]:
    """Resolve a natural-language agency name (or numeric Agy code) to the
    matching database records.

    Returns up to 3 matches ordered by fuzzy score (descending).
    Each result: {"agy_code": int, "agency_name": str, "score": float}
    """
    # Exact numeric match
    if name.strip().lstrip("0").isdigit() or name.strip().isdigit():
        try:
            code = int(name.strip())
        except ValueError:
            pass
        else:
            if code in _AGENCY_CODE_MAP:
                entry = _AGENCIES[_AGENCY_CODE_MAP[code]]
                return [{"agy_code": entry["agy_code"], "agency_name": entry["agency_name"], "score": 100.0}]

    hits = _fuzzy_extract(name, _AGENCY_NAMES)
    results = []
    for matched_name, score, idx in hits:
        entry = _AGENCIES[idx]
        results.append(
            {"agy_code": entry["agy_code"], "agency_name": entry["agency_name"], "score": round(score, 2)}
        )
    return results


# ---------------------------------------------------------------------------
# Tool 2 – resolve_category
# ---------------------------------------------------------------------------

@mcp.tool()
def resolve_category(name: str) -> list[dict[str, Any]]:
    """Resolve a natural-language category name to matching Object records,
    including their child subcategories.

    Returns up to 3 matches.
    Each result: {"object_code": str, "category_name": str,
                  "subcategories": [{"subobj_code": str, "subcategory_name": str}]}
    """
    hits = _fuzzy_extract(name, _CATEGORY_NAMES)
    results = []
    for _matched, _score, idx in hits:
        cat = _CATEGORIES[idx]
        results.append(
            {
                "object_code": cat["object_code"],
                "category_name": cat["category_name"],
                "subcategories": cat["subcategories"],
            }
        )
    return results


# ---------------------------------------------------------------------------
# Tool 3 – resolve_subcategory
# ---------------------------------------------------------------------------

@mcp.tool()
def resolve_subcategory(name: str) -> list[dict[str, Any]]:
    """Resolve a natural-language subcategory name to matching Subobj records.

    Returns up to 3 matches.
    Each result: {"subobj_code": str, "subcategory_name": str,
                  "parent_object_code": str, "parent_category": str}
    """
    hits = _fuzzy_extract(name, _SUBCATEGORY_NAMES)
    results = []
    for _matched, _score, idx in hits:
        results.append(dict(_SUBCATEGORIES[idx]))
    return results


# ---------------------------------------------------------------------------
# Tool 4 – search_entities
# ---------------------------------------------------------------------------

@mcp.tool()
def search_entities(query: str) -> dict[str, list[dict[str, Any]]]:
    """Search across agencies, categories, and subcategories simultaneously.

    Returns top 3 matches per type:
    {
        "agencies":      [{"agy_code": int, "agency_name": str, "score": float}],
        "categories":    [{"object_code": str, "category_name": str,
                           "subcategories": [...]}],
        "subcategories": [{"subobj_code": str, "subcategory_name": str,
                           "parent_object_code": str, "parent_category": str}],
    }
    """
    agencies = resolve_agency(query)
    categories = resolve_category(query)
    subcategories = resolve_subcategory(query)
    return {
        "agencies": agencies,
        "categories": categories,
        "subcategories": subcategories,
    }


# ---------------------------------------------------------------------------
# Tool 5 – get_column_metadata
# ---------------------------------------------------------------------------

@mcp.tool()
def get_column_metadata() -> dict[str, Any]:
    """Return the full data dictionary for the vendor_payments table.

    The JSON file is read once and cached in memory for subsequent calls.
    """
    global _DATA_DICT
    if _DATA_DICT is None:
        with open(_DICT_PATH, encoding="utf-8") as fh:
            _DATA_DICT = json.load(fh)
    return _DATA_DICT


# ---------------------------------------------------------------------------
# Standalone entry-point
# ---------------------------------------------------------------------------
if __name__ == "__main__":
    mcp.run()
