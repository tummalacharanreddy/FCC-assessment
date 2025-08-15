import os
import sqlite3
from pathlib import Path

# Default DB path created by your loader script
DEFAULT_DB = Path(r"C:\Users\chara\PyCharmMiscProject\FCC-assessment\data\fcc_dv.db")

db_path = Path(os.getenv("FCC_DV_DB", str(DEFAULT_DB)))

if not db_path.exists():
    print(f"[ERROR] SQLite DB not found at {db_path}. Run phase1_from_scratch_dv_sqlite.py first.")
    exit(1)

conn = sqlite3.connect(db_path)
conn.execute("PRAGMA foreign_keys=OFF;")

print(f"[INFO] Connected to database: {db_path}")

# Example: list all tables
tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()
print(f"[INFO] Tables found: {[t[0] for t in tables]}")

# Example: check if a column exists in stg_status_code
columns = conn.execute("PRAGMA table_info(stg_status_code);").fetchall()
col_names = [col[1] for col in columns]
print(f"[INFO] Columns in stg_status_code: {col_names}")

if "play_session_status_code" in col_names:
    print("[PASS] Column 'play_session_status_code' exists ✅")
else:
    print("[FAIL] Column 'play_session_status_code' is missing ❌")

conn.close()
