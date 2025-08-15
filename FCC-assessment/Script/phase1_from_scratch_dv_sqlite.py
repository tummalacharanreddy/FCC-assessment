# phase1_from_scratch_dv_sqlite.py  (DROP-IN FIX)
# Phase 1: CSV -> Staging -> Data Vault 2.0 in SQLite (no Hadoop/Spark)
# Adds robust header aliasing to match staging/DV schema automatically.

import sqlite3
from pathlib import Path
from datetime import datetime
import pandas as pd

# ---------------------------
# CONFIGURE YOUR PATHS HERE
# ---------------------------
INPUT_DIR = Path(r"C:\Users\chara\PyCharmMiscProject\FCC-assessment\input\xlsx\entities")  # CSVs live here
DB_PATH   = Path(r"C:\Users\chara\PyCharmMiscProject\FCC-assessment\data\fcc_dv.db")       # SQLite file to create
RECORD_SOURCE = "csv_ingest_phase1"
LOAD_DTS = datetime.utcnow().isoformat(timespec="seconds") + "Z"

FILES = {
    "user": "user.csv",
    "user_registration": "user_registration.csv",
    "user_plan": "user_plan.csv",
    "user_payment_detail": "user_payment_detail.csv",
    "plan": "plan.csv",
    "plan_payment_frequency": "plan_payment_frequency.csv",
    "user_play_session": "user_play_session.csv",
    "status_code": "status_code.csv",
    "channel_code": "channel_code.csv",
}

# ---- Column aliases to normalize headers coming from various CSVs ----
# left = source column (what might be in your CSV), right = target column (what staging expects)
COLUMN_ALIASES = {
    "status_code": {
        "play_session_status_code": "status_code",
    },
    "channel_code": {
        "play_session_channel_code": "channel_code",
    },
    "user_play_session": {
        "session_id": "play_session_id",   # just in case some files use 'session_id'
        "channel": "channel_code",         # defensive
        "status": "status_code",           # defensive
    },
    "plan": {
        "payment_frequency": "payment_frequency_code",  # defensive
        "cost": "cost_amount",                          # defensive
    },
    "plan_payment_frequency": {
        "payment_frequency": "payment_frequency_code",  # defensive
    },
}

# ---------------------------
# HELPERS
# ---------------------------
def normalize_headers(df: pd.DataFrame) -> pd.DataFrame:
    df.columns = [str(c).strip() for c in df.columns]
    return df

def apply_aliases(df: pd.DataFrame, table_key: str) -> pd.DataFrame:
    """Rename columns per table-specific alias map (if any)."""
    aliases = COLUMN_ALIASES.get(table_key, {})
    existing = {src: tgt for src, tgt in aliases.items() if src in df.columns}
    if existing:
        df = df.rename(columns=existing)
    return df

def read_csv_or_empty(name: str) -> pd.DataFrame:
    path = INPUT_DIR / FILES[name]
    if not path.exists():
        print(f"[WARN] Missing: {path}")
        return pd.DataFrame()
    df = pd.read_csv(path)
    df = normalize_headers(df)
    df = apply_aliases(df, name)
    return df

def exec_many(conn: sqlite3.Connection, stmts: list[str]):
    cur = conn.cursor()
    for s in stmts:
        cur.execute(s)
    conn.commit()

# ---------------------------
# 1) CREATE STAGING TABLES
# ---------------------------
DDL_STAGING = [
    "DROP TABLE IF EXISTS stg_user;",
    """CREATE TABLE stg_user (
        user_id INTEGER,
        ip_address TEXT,
        social_media_handle TEXT,
        email TEXT
    );""",
    "DROP TABLE IF EXISTS stg_user_registration;",
    """CREATE TABLE stg_user_registration (
        user_registration_id INTEGER,
        user_id INTEGER,
        username TEXT,
        email TEXT,
        first_name TEXT,
        last_name TEXT
    );""",
    "DROP TABLE IF EXISTS stg_plan;",
    """CREATE TABLE stg_plan (
        plan_id INTEGER,
        payment_frequency_code TEXT,
        cost_amount REAL
    );""",
    "DROP TABLE IF EXISTS stg_plan_payment_frequency;",
    """CREATE TABLE stg_plan_payment_frequency (
        payment_frequency_code TEXT,
        english_description TEXT,
        french_description TEXT
    );""",
    "DROP TABLE IF EXISTS stg_user_plan;",
    """CREATE TABLE stg_user_plan (
        user_registration_id INTEGER,
        payment_detail_id INTEGER,
        plan_id INTEGER,
        start_date TEXT,
        end_date TEXT
    );""",
    "DROP TABLE IF EXISTS stg_user_payment_detail;",
    """CREATE TABLE stg_user_payment_detail (
        payment_detail_id INTEGER,
        payment_method_code TEXT,
        payment_method_value TEXT,
        payment_method_expiry TEXT
    );""",
    "DROP TABLE IF EXISTS stg_user_play_session;",
    """CREATE TABLE stg_user_play_session (
        play_session_id INTEGER,
        user_id INTEGER,
        start_datetime TEXT,
        end_datetime TEXT,
        channel_code TEXT,
        status_code TEXT,
        total_score INTEGER
    );""",
    "DROP TABLE IF EXISTS stg_status_code;",
    """CREATE TABLE stg_status_code (
        status_code TEXT,
        english_description TEXT,
        french_description TEXT
    );""",
    "DROP TABLE IF EXISTS stg_channel_code;",
    """CREATE TABLE stg_channel_code (
        channel_code TEXT,
        english_description TEXT,
        french_description TEXT
    );""",
]

# ---------------------------
# 2) CREATE DV2 TABLES
# ---------------------------
DDL_DV = [
    # Hubs
    "DROP TABLE IF EXISTS hub_user;",
    """CREATE TABLE hub_user (
        user_hk TEXT PRIMARY KEY,   -- 'U:'||user_id
        user_id INTEGER,
        load_dts TEXT,
        record_source TEXT
    );""",
    "DROP TABLE IF EXISTS hub_plan;",
    """CREATE TABLE hub_plan (
        plan_hk TEXT PRIMARY KEY,   -- 'P:'||plan_id
        plan_id INTEGER,
        load_dts TEXT,
        record_source TEXT
    );""",
    "DROP TABLE IF EXISTS hub_session;",
    """CREATE TABLE hub_session (
        session_hk TEXT PRIMARY KEY,  -- 'S:'||play_session_id
        play_session_id INTEGER,
        load_dts TEXT,
        record_source TEXT
    );""",

    # Links
    "DROP TABLE IF EXISTS lnk_user_plan;",
    """CREATE TABLE lnk_user_plan (
        user_plan_lk TEXT PRIMARY KEY, -- 'UL:'||user_id||'|'||plan_id||'|'||start_date
        user_hk TEXT,
        plan_hk TEXT,
        user_id INTEGER,
        plan_id INTEGER,
        start_date TEXT,
        end_date TEXT,
        load_dts TEXT,
        record_source TEXT
    );""",
    "DROP TABLE IF EXISTS lnk_user_session;",
    """CREATE TABLE lnk_user_session (
        user_session_lk TEXT PRIMARY KEY, -- 'US:'||user_id||'|'||play_session_id
        user_hk TEXT,
        session_hk TEXT,
        user_id INTEGER,
        play_session_id INTEGER,
        load_dts TEXT,
        record_source TEXT
    );""",

    # Satellites
    "DROP TABLE IF EXISTS sat_user_profile;",
    """CREATE TABLE sat_user_profile (
        user_hk TEXT,
        user_id INTEGER,
        email TEXT,
        ip_address TEXT,
        social_media_handle TEXT,
        load_dts TEXT,
        record_source TEXT
    );""",
    "DROP TABLE IF EXISTS sat_plan_details;",
    """CREATE TABLE sat_plan_details (
        plan_hk TEXT,
        plan_id INTEGER,
        payment_frequency_code TEXT,
        cost_amount REAL,
        load_dts TEXT,
        record_source TEXT
    );""",
    "DROP TABLE IF EXISTS sat_userplan_subscription;",
    """CREATE TABLE sat_userplan_subscription (
        user_plan_lk TEXT,
        user_id INTEGER,
        plan_id INTEGER,
        start_date TEXT,
        end_date TEXT,
        payment_detail_id INTEGER,
        payment_method_code TEXT,
        payment_method_value TEXT,
        payment_method_expiry TEXT,
        payment_frequency_code TEXT,
        cost_amount REAL,
        load_dts TEXT,
        record_source TEXT
    );""",
    "DROP TABLE IF EXISTS sat_session_info;",
    """CREATE TABLE sat_session_info (
        session_hk TEXT,
        play_session_id INTEGER,
        user_id INTEGER,
        start_datetime TEXT,
        end_datetime TEXT,
        channel_code TEXT,
        status_code TEXT,
        total_score INTEGER,
        load_dts TEXT,
        record_source TEXT
    );""",

    # Helpful indexes
    "CREATE INDEX IF NOT EXISTS ix_hub_user_id ON hub_user(user_id);",
    "CREATE INDEX IF NOT EXISTS ix_hub_plan_id ON hub_plan(plan_id);",
    "CREATE INDEX IF NOT EXISTS ix_hub_sess_id ON hub_session(play_session_id);",
    "CREATE INDEX IF NOT EXISTS ix_lnk_up_user ON lnk_user_plan(user_hk);",
    "CREATE INDEX IF NOT EXISTS ix_lnk_up_plan ON lnk_user_plan(plan_hk);",
    "CREATE INDEX IF NOT EXISTS ix_lnk_us_user ON lnk_user_session(user_hk);",
    "CREATE INDEX IF NOT EXISTS ix_lnk_us_sess ON lnk_user_session(session_hk);",
]

# ---------------------------
# MAIN
# ---------------------------
def main():
    # 0) Connect / create DB and schema
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    with sqlite3.connect(DB_PATH) as conn:
        conn.execute("PRAGMA journal_mode=WAL;")
        exec_many(conn, DDL_STAGING)
        exec_many(conn, DDL_DV)

        # 1) Load CSVs into staging (with header aliasing)
        print("[INFO] Loading CSVs into staging tables...")
        def load(df: pd.DataFrame, table: str):
            if df.empty:
                print(f"[WARN] No data for {table}")
                return
            df.to_sql(table, conn, if_exists="append", index=False)

        load(read_csv_or_empty("user"), "stg_user")
        load(read_csv_or_empty("user_registration"), "stg_user_registration")
        load(read_csv_or_empty("plan"), "stg_plan")
        load(read_csv_or_empty("plan_payment_frequency"), "stg_plan_payment_frequency")
        load(read_csv_or_empty("user_plan"), "stg_user_plan")
        load(read_csv_or_empty("user_payment_detail"), "stg_user_payment_detail")
        load(read_csv_or_empty("user_play_session"), "stg_user_play_session")
        load(read_csv_or_empty("status_code"), "stg_status_code")
        load(read_csv_or_empty("channel_code"), "stg_channel_code")

        # 2) Populate Hubs
        print("[INFO] Inserting Hubs...")
        conn.execute("""
            INSERT OR IGNORE INTO hub_user (user_hk, user_id, load_dts, record_source)
            SELECT DISTINCT 'U:' || CAST(user_id AS TEXT), user_id, ?, ?
            FROM stg_user
            WHERE user_id IS NOT NULL;
        """, (LOAD_DTS, RECORD_SOURCE))
        conn.execute("""
            INSERT OR IGNORE INTO hub_plan (plan_hk, plan_id, load_dts, record_source)
            SELECT DISTINCT 'P:' || CAST(plan_id AS TEXT), plan_id, ?, ?
            FROM stg_plan
            WHERE plan_id IS NOT NULL;
        """, (LOAD_DTS, RECORD_SOURCE))
        conn.execute("""
            INSERT OR IGNORE INTO hub_session (session_hk, play_session_id, load_dts, record_source)
            SELECT DISTINCT 'S:' || CAST(play_session_id AS TEXT), play_session_id, ?, ?
            FROM stg_user_play_session
            WHERE play_session_id IS NOT NULL;
        """, (LOAD_DTS, RECORD_SOURCE))

        # 3) Populate Links
        print("[INFO] Inserting Links...")
        conn.execute("""
            WITH up AS (
              SELECT ur.user_id, p.plan_id, up.start_date, up.end_date
              FROM stg_user_plan up
              JOIN stg_user_registration ur ON ur.user_registration_id = up.user_registration_id
              JOIN stg_plan p ON p.plan_id = up.plan_id
            )
            INSERT OR IGNORE INTO lnk_user_plan (
              user_plan_lk, user_hk, plan_hk, user_id, plan_id, start_date, end_date, load_dts, record_source
            )
            SELECT
              'UL:' || CAST(user_id AS TEXT) || '|' || CAST(plan_id AS TEXT) || '|' || COALESCE(start_date, ''),
              'U:' || CAST(user_id AS TEXT),
              'P:' || CAST(plan_id AS TEXT),
              user_id, plan_id, start_date, end_date, ?, ?
            FROM up
            WHERE user_id IS NOT NULL AND plan_id IS NOT NULL;
        """, (LOAD_DTS, RECORD_SOURCE))

        conn.execute("""
            INSERT OR IGNORE INTO lnk_user_session (
              user_session_lk, user_hk, session_hk, user_id, play_session_id, load_dts, record_source
            )
            SELECT
              'US:' || CAST(user_id AS TEXT) || '|' || CAST(play_session_id AS TEXT),
              'U:' || CAST(user_id AS TEXT),
              'S:' || CAST(play_session_id AS TEXT),
              user_id, play_session_id, ?, ?
            FROM stg_user_play_session
            WHERE user_id IS NOT NULL AND play_session_id IS NOT NULL;
        """, (LOAD_DTS, RECORD_SOURCE))

        # 4) Populate Satellites
        print("[INFO] Inserting Satellites...")
        conn.execute("""
            INSERT OR REPLACE INTO sat_user_profile (
              user_hk, user_id, email, ip_address, social_media_handle, load_dts, record_source
            )
            SELECT
              'U:' || CAST(user_id AS TEXT),
              user_id,
              email,
              ip_address,
              social_media_handle,
              ?, ?
            FROM stg_user
            WHERE user_id IS NOT NULL;
        """, (LOAD_DTS, RECORD_SOURCE))

        conn.execute("""
            INSERT OR REPLACE INTO sat_plan_details (
              plan_hk, plan_id, payment_frequency_code, cost_amount, load_dts, record_source
            )
            SELECT
              'P:' || CAST(plan_id AS TEXT),
              plan_id,
              payment_frequency_code,
              cost_amount,
              ?, ?
            FROM stg_plan
            WHERE plan_id IS NOT NULL;
        """, (LOAD_DTS, RECORD_SOURCE))

        conn.execute("""
            WITH upx AS (
              SELECT ur.user_id, up.payment_detail_id, up.plan_id, up.start_date, up.end_date
              FROM stg_user_plan up
              JOIN stg_user_registration ur ON ur.user_registration_id = up.user_registration_id
            ),
            up_pay AS (
              SELECT upx.*, pd.payment_method_code, pd.payment_method_value, pd.payment_method_expiry
              FROM upx
              LEFT JOIN stg_user_payment_detail pd ON pd.payment_detail_id = upx.payment_detail_id
            ),
            up_full AS (
              SELECT up_pay.*, p.payment_frequency_code, p.cost_amount
              FROM up_pay
              LEFT JOIN stg_plan p ON p.plan_id = up_pay.plan_id
            )
            INSERT OR REPLACE INTO sat_userplan_subscription (
              user_plan_lk, user_id, plan_id, start_date, end_date,
              payment_detail_id, payment_method_code, payment_method_value, payment_method_expiry,
              payment_frequency_code, cost_amount, load_dts, record_source
            )
            SELECT
              'UL:' || CAST(user_id AS TEXT) || '|' || CAST(plan_id AS TEXT) || '|' || COALESCE(start_date,''),
              user_id, plan_id, start_date, end_date,
              payment_detail_id, payment_method_code, payment_method_value, payment_method_expiry,
              payment_frequency_code, cost_amount, ?, ?
            FROM up_full;
        """, (LOAD_DTS, RECORD_SOURCE))

        conn.execute("""
            INSERT OR REPLACE INTO sat_session_info (
              session_hk, play_session_id, user_id, start_datetime, end_datetime,
              channel_code, status_code, total_score, load_dts, record_source
            )
            SELECT
              'S:' || CAST(play_session_id AS TEXT),
              play_session_id, user_id, start_datetime, end_datetime,
              channel_code, status_code, total_score, ?, ?
            FROM stg_user_play_session;
        """, (LOAD_DTS, RECORD_SOURCE))

        # 5) Quick counts
        print("[INFO] DV2 row counts:")
        for tbl in [
            "hub_user","hub_plan","hub_session",
            "lnk_user_plan","lnk_user_session",
            "sat_user_profile","sat_plan_details","sat_userplan_subscription","sat_session_info"
        ]:
            cur = conn.execute(f"SELECT COUNT(*) FROM {tbl}")
            cnt = cur.fetchone()[0]
            print(f"  {tbl:<28} {cnt}")

    print(f"[DONE] SQLite DB created at: {DB_PATH}")

if __name__ == "__main__":
    main()
