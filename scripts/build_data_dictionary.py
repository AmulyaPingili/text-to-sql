"""
Generate data/data_dictionary.json and data/roles.json from the SQLite DB.
Idempotent. Run after migrate.py.
Usage: python scripts/build_data_dictionary.py
"""
import json
import sqlite3
from pathlib import Path

ROOT = Path(__file__).parent.parent
DB_PATH = ROOT / "data" / "vendor_payments.db"
OUT_DICT = ROOT / "data" / "data_dictionary.json"
OUT_ROLES = ROOT / "data" / "roles.json"

FMONTH_CALENDAR = {
    1: "Jan-2022", 2: "Feb-2022", 3: "Mar-2022", 4: "Apr-2022",
    5: "May-2022", 6: "Jun-2022", 7: "Jul-2022", 8: "Aug-2022",
    9: "Sep-2022", 10: "Oct-2022", 11: "Nov-2022", 12: "Dec-2022",
    13: "Jan-2023", 14: "Feb-2023", 15: "Mar-2023", 16: "Apr-2023",
    17: "May-2023", 18: "Jun-2023", 19: "Jul-2023", 20: "Aug-2023",
    21: "Sep-2023", 22: "Oct-2023", 23: "Nov-2023", 24: "Dec-2023",
}


def build_lookup(cur, code_col, name_col) -> dict:
    rows = cur.execute(
        f"SELECT TRIM({code_col}), TRIM({name_col}) FROM vendor_payments "
        f"GROUP BY {code_col}, {name_col} ORDER BY {code_col}"
    ).fetchall()
    return {code: name for code, name in rows}


def build_dictionary(cur) -> dict:
    row_count = cur.execute("SELECT COUNT(*) FROM vendor_payments").fetchone()[0]
    amount_stats = cur.execute(
        "SELECT MIN(Amount), MAX(Amount), AVG(Amount) FROM vendor_payments"
    ).fetchone()

    agency_map = build_lookup(cur, "Agy", "Agency")
    category_map = build_lookup(cur, "Object", "Category")
    subcategory_map = build_lookup(cur, "Subobj", "SubCategory")

    # Build Object -> [Subobj codes] hierarchy
    hierarchy = {}
    for subobj in subcategory_map:
        parent = subobj[0]  # first char of Subobj matches Object code
        hierarchy.setdefault(parent, []).append(subobj)

    return {
        "table": "vendor_payments",
        "description": (
            "Washington State vendor payment records for biennium 2021-23. "
            "Each row is a single payment transaction from a state agency to a vendor."
        ),
        "row_count": row_count,
        "columns": [
            {
                "name": "Bien",
                "sql_name": "Bien",
                "description": "Budget biennium identifier. Always '2021-23' in this dataset.",
                "type": "text",
                "cardinality": 1,
                "nullable": False,
                "filterable": False,
                "notes": "Ignore in queries — single value, adds no filtering value.",
            },
            {
                "name": "FY",
                "sql_name": "FY",
                "description": "Fiscal year of the payment.",
                "type": "integer",
                "cardinality": 2,
                "nullable": False,
                "filterable": True,
                "sample_values": [2022, 2023],
                "notes": "Use when user asks about a specific year.",
            },
            {
                "name": "FMonth",
                "sql_name": "FMonth",
                "description": (
                    "Sequential fiscal month across the biennium (1–24). "
                    "FMonth 1 = Jan 2022, FMonth 12 = Dec 2022, "
                    "FMonth 13 = Jan 2023, FMonth 24 = Dec 2023."
                ),
                "type": "integer",
                "cardinality": 24,
                "nullable": False,
                "filterable": True,
                "range": {"min": 1, "max": 24},
                "calendar_map": FMONTH_CALENDAR,
                "notes": (
                    "To filter by calendar month/year, convert using calendar_map. "
                    "E.g., 'March 2023' = FMonth 15."
                ),
            },
            {
                "name": "Agy",
                "sql_name": "Agy",
                "description": "Numeric agency code. Foreign key to Agency column.",
                "type": "integer",
                "cardinality": len(agency_map),
                "nullable": False,
                "filterable": True,
                "lookup_map": agency_map,
                "notes": "Use with Agency column for human-readable names. Prefer filtering by Agy integer for performance.",
            },
            {
                "name": "Agency",
                "sql_name": "Agency",
                "description": "Full name of the state agency making the payment.",
                "type": "text",
                "cardinality": len(agency_map),
                "nullable": False,
                "filterable": True,
                "notes": "Use LIKE for partial name matches. Values have trailing spaces — use TRIM().",
            },
            {
                "name": "Object",
                "sql_name": "Object",
                "description": "Single-letter category code for the payment type.",
                "type": "text",
                "cardinality": len(category_map),
                "nullable": False,
                "filterable": True,
                "lookup_map": category_map,
                "hierarchy": hierarchy,
                "notes": "Parent of Subobj. E.g., Object 'E' = 'Goods and Services', Subobj 'EC' = 'Utilities'.",
            },
            {
                "name": "Category",
                "sql_name": "Category",
                "description": "Human-readable name for the Object code.",
                "type": "text",
                "cardinality": len(category_map),
                "nullable": False,
                "filterable": True,
                "notes": "Use TRIM() for comparisons.",
            },
            {
                "name": "Subobj",
                "sql_name": "Subobj",
                "description": "Two-character sub-category code. First character matches Object code.",
                "type": "text",
                "cardinality": len(subcategory_map),
                "nullable": False,
                "filterable": True,
                "lookup_map": subcategory_map,
                "notes": "More granular than Object. E.g., 'EC' = Utilities, 'ED' = Land and Buildings.",
            },
            {
                "name": "SubCategory",
                "sql_name": "SubCategory",
                "description": "Human-readable name for the Subobj code.",
                "type": "text",
                "cardinality": len(subcategory_map),
                "nullable": False,
                "filterable": True,
                "notes": "Use TRIM() for comparisons. 77 unique names for 80 codes (some codes share names).",
            },
            {
                "name": "Vendor",
                "sql_name": "Vendor",
                "description": "Name of the vendor or individual receiving payment.",
                "type": "text",
                "cardinality": 97519,
                "nullable": False,
                "filterable": True,
                "sensitive": True,
                "notes": (
                    "High cardinality (97k). Always use LIKE for partial matching. "
                    "Values have trailing spaces — use TRIM(). "
                    "Restricted for public and oversight roles."
                ),
            },
            {
                "name": "Amount",
                "sql_name": "Amount",
                "description": "Payment amount in USD. Can be negative (refunds/corrections).",
                "type": "float",
                "cardinality": 420364,
                "nullable": False,
                "filterable": True,
                "range": {
                    "min": round(amount_stats[0], 2),
                    "max": round(amount_stats[1], 2),
                    "mean": round(amount_stats[2], 2),
                },
                "notes": (
                    f"1,083 negative values = refunds or corrections. "
                    "Use SUM(Amount) for totals, AVG(Amount) for averages. "
                    "Max single payment ~$795M."
                ),
            },
        ],
        "common_aggregations": [
            "SUM(Amount) — total spend",
            "COUNT(*) — number of transactions",
            "AVG(Amount) — average payment size",
            "COUNT(DISTINCT Vendor) — unique vendors",
            "COUNT(DISTINCT Agy) — number of agencies",
        ],
        "query_tips": [
            "Always TRIM() text columns in WHERE clauses.",
            "Use Agy integer filter (not Agency text) for better performance.",
            "Negative Amount rows are refunds — use WHERE Amount > 0 to exclude them unless asked.",
            "FMonth calendar_map is authoritative for month/year translation.",
            "Subobj first character always equals its parent Object code.",
        ],
    }


def build_roles() -> dict:
    return {
        "roles": {
            "public": {
                "description": "Journalists, citizen researchers, academics. Aggregate only, no vendor names, no subcategory filter.",
                "agency_scope": "all",
                "allow_vendor": False,
                "allow_subcategory_filter": False,
                "aggregation_only": True,
            },
            "oversight": {
                "description": "Policy analysts, city councilmembers, legislators, budget auditors. Aggregate only, no vendor names, subcategory filter allowed.",
                "agency_scope": "all",
                "allow_vendor": False,
                "allow_subcategory_filter": True,
                "aggregation_only": True,
            },
            "agency_staff": {
                "description": "Agency budget officers, directors, procurement officers. Full detail for own agency only.",
                "agency_scope": "own",
                "allow_vendor": True,
                "allow_subcategory_filter": True,
                "aggregation_only": False,
                "notes": "Enforce: WHERE Agy = {user.agency_id}",
            },
            "internal_finance": {
                "description": "State CFO, auditors, finance analysts. Full detail across all agencies.",
                "agency_scope": "all",
                "allow_vendor": True,
                "allow_subcategory_filter": True,
                "aggregation_only": False,
            },
        },
        "users": {
            "alice": {"role": "internal_finance", "agency_id": None, "display": "Alice — Internal Finance"},
            "bob": {"role": "agency_staff", "agency_id": 107, "display": "Bob — Health Care Authority"},
            "carol": {"role": "agency_staff", "agency_id": 461, "display": "Carol — Ecology Dept"},
            "dave": {"role": "public", "agency_id": None, "display": "Dave — Public Researcher"},
            "eve": {"role": "oversight", "agency_id": None, "display": "Eve — Policy Analyst"},
        },
    }


def main():
    con = sqlite3.connect(DB_PATH)
    cur = con.cursor()

    print("Building data dictionary...")
    dictionary = build_dictionary(cur)
    con.close()

    OUT_DICT.parent.mkdir(parents=True, exist_ok=True)

    with open(OUT_DICT, "w") as f:
        json.dump(dictionary, f, indent=2)
    print(f"Saved: {OUT_DICT}")

    roles = build_roles()
    with open(OUT_ROLES, "w") as f:
        json.dump(roles, f, indent=2)
    print(f"Saved: {OUT_ROLES}")


if __name__ == "__main__":
    main()
