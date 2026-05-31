"""
Migrate vendor payment CSVs to SQLite.
Idempotent: drops and recreates table on each run.
Usage: python scripts/migrate.py
"""
import sqlite3
import pandas as pd
from pathlib import Path

ROOT = Path(__file__).parent.parent
DB_PATH = ROOT / "data" / "vendor_payments.db"
CSV_FILES = [
    ROOT / "Vendor-Payments_2021-23(FY 2022).csv",
    ROOT / "Vendor-Payments_2021-23(FY 2023).csv",
]

STR_COLS = ["Bien", "Agency", "Category", "SubCategory", "Vendor"]


def load_csv(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, dtype=str)
    for col in STR_COLS:
        if col in df.columns:
            df[col] = df[col].str.strip()
    df["FY"] = pd.to_numeric(df["FY"], errors="coerce").astype("Int64")
    df["FMonth"] = pd.to_numeric(df["FMonth"], errors="coerce").astype("Int64")
    df["Agy"] = pd.to_numeric(df["Agy"], errors="coerce").astype("Int64")
    df["Amount"] = pd.to_numeric(df["Amount"], errors="coerce")
    return df


def main():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    print("Loading CSVs...")
    frames = [load_csv(f) for f in CSV_FILES]
    df = pd.concat(frames, ignore_index=True)
    print(f"Total rows: {len(df):,}")

    print(f"Writing to {DB_PATH}...")
    con = sqlite3.connect(DB_PATH)
    df.to_sql("vendor_payments", con, if_exists="replace", index=False)

    print("Creating indexes...")
    cur = con.cursor()
    cur.execute("CREATE INDEX IF NOT EXISTS idx_fy ON vendor_payments(FY)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_agency ON vendor_payments(Agy)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_vendor ON vendor_payments(Vendor)")
    cur.execute("CREATE INDEX IF NOT EXISTS idx_category ON vendor_payments(Object)")
    con.commit()

    row_count = cur.execute("SELECT COUNT(*) FROM vendor_payments").fetchone()[0]
    con.close()
    print(f"Done. {row_count:,} rows in vendor_payments.")


if __name__ == "__main__":
    main()
