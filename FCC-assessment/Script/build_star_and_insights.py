# build_star_and_insights.py
# Create a STAR schema from your existing SQLite Data Vault 2.0 DB,

from pathlib import Path
import sqlite3
from textwrap import dedent

# === CONFIG ===
DV_DB = Path(r"C:\Users\chara\PyCharmMiscProject\FCC-assessment\data\fcc_dv.db")          # source DV db
STAR_DB = Path(r"C:\Users\chara\PyCharmMiscProject\FCC-assessment\data\star_analytics.db") # new star db to create

def exec_script(conn, sql):
    conn.executescript(sql)
    conn.commit()

def scalar(conn, sql):
    return conn.execute(sql).fetchone()[0]

def main():
    assert DV_DB.exists(), f"DV DB not found at {DV_DB}. Run the DV phase first."

    # fresh STAR db
    if STAR_DB.exists():
        STAR_DB.unlink()

    dv = sqlite3.connect(str(DV_DB))
    star = sqlite3.connect(str(STAR_DB))

    # 1) Create STAR schema
    star_ddl = dedent("""
    PRAGMA journal_mode=WAL;

    DROP TABLE IF EXISTS dim_user;
    CREATE TABLE dim_user (
      user_key TEXT PRIMARY KEY,        -- 'U:'||user_id
      user_id INTEGER,
      email TEXT,
      ip_address TEXT,
      social_media_handle TEXT
    );

    DROP TABLE IF EXISTS dim_plan;
    CREATE TABLE dim_plan (
      plan_key TEXT PRIMARY KEY,        -- 'P:'||plan_id
      plan_id INTEGER,
      payment_frequency_code TEXT,
      cost_amount REAL
    );

    DROP TABLE IF EXISTS dim_channel;
    CREATE TABLE dim_channel (
      channel_code TEXT PRIMARY KEY,
      english_description TEXT,
      french_description  TEXT
    );

    DROP TABLE IF EXISTS dim_status;
    CREATE TABLE dim_status (
      status_code TEXT PRIMARY KEY,
      english_description TEXT,
      french_description  TEXT
    );

    DROP TABLE IF EXISTS dim_payment_frequency;
    CREATE TABLE dim_payment_frequency (
      payment_frequency_code TEXT PRIMARY KEY,
      english_description TEXT,
      french_description  TEXT
    );

    DROP TABLE IF EXISTS fact_sessions;
    CREATE TABLE fact_sessions (
      play_session_id INTEGER PRIMARY KEY,
      user_key TEXT,
      channel_code TEXT,
      status_code  TEXT,
      start_datetime TEXT,
      end_datetime   TEXT,
      total_score INTEGER
    );

    DROP TABLE IF EXISTS fact_revenue;
    CREATE TABLE fact_revenue (
      user_plan_lk TEXT PRIMARY KEY,
      user_key TEXT,
      plan_key TEXT,
      start_date TEXT,
      end_date   TEXT,
      payment_frequency_code TEXT,
      cost_amount REAL
    );

    CREATE INDEX IF NOT EXISTS ix_fact_sessions_user ON fact_sessions(user_key);
    CREATE INDEX IF NOT EXISTS ix_fact_sessions_channel ON fact_sessions(channel_code);
    CREATE INDEX IF NOT EXISTS ix_fact_sessions_status  ON fact_sessions(status_code);
    CREATE INDEX IF NOT EXISTS ix_fact_revenue_user ON fact_revenue(user_key);
    CREATE INDEX IF NOT EXISTS ix_fact_revenue_plan ON fact_revenue(plan_key);
    """)
    exec_script(star, star_ddl)

    # 2) Populate DIMs from DV & staging in the same DV DB
    # dim_user from sat_user_profile (1 row per user_hk; take last one if duplicates)
    star.execute(dedent("""
    INSERT INTO dim_user (user_key, user_id, email, ip_address, social_media_handle)
    SELECT s.user_hk, s.user_id, s.email, s.ip_address, s.social_media_handle
    FROM (
      SELECT user_hk, MAX(load_dts) AS max_dts
      FROM sat_user_profile
      GROUP BY user_hk
    ) x
    JOIN sat_user_profile s
      ON s.user_hk = x.user_hk AND s.load_dts = x.max_dts;
    """))

    # dim_plan from sat_plan_details (latest snapshot per plan_hk)
    star.execute(dedent("""
    INSERT INTO dim_plan (plan_key, plan_id, payment_frequency_code, cost_amount)
    SELECT s.plan_hk, s.plan_id, s.payment_frequency_code, s.cost_amount
    FROM (
      SELECT plan_hk, MAX(load_dts) AS max_dts
      FROM sat_plan_details
      GROUP BY plan_hk
    ) x
    JOIN sat_plan_details s
      ON s.plan_hk = x.plan_hk AND s.load_dts = x.max_dts;
    """))

    # dim_channel from staging
    star.execute("INSERT INTO dim_channel SELECT channel_code, english_description, french_description FROM stg_channel_code;")

    # dim_status from staging
    star.execute("INSERT INTO dim_status SELECT status_code, english_description, french_description FROM stg_status_code;")

    # dim_payment_frequency from staging
    star.execute("INSERT INTO dim_payment_frequency SELECT payment_frequency_code, english_description, french_description FROM stg_plan_payment_frequency;")

    star.commit()

    # 3) Populate FACTS
    # fact_sessions from sat_session_info (one per play_session_id)
    star.execute(dedent("""
    INSERT INTO fact_sessions (play_session_id, user_key, channel_code, status_code, start_datetime, end_datetime, total_score)
    SELECT
      s.play_session_id,
      'U:' || CAST(s.user_id AS TEXT) AS user_key,
      s.channel_code,
      s.status_code,
      s.start_datetime,
      s.end_datetime,
      s.total_score
    FROM sat_session_info s;
    """))

    # fact_revenue from sat_userplan_subscription (one row per user_plan_lk)
    star.execute(dedent("""
    INSERT INTO fact_revenue (user_plan_lk, user_key, plan_key, start_date, end_date, payment_frequency_code, cost_amount)
    SELECT
      s.user_plan_lk,
      'U:' || CAST(s.user_id AS TEXT) AS user_key,
      'P:' || CAST(s.plan_id AS TEXT) AS plan_key,
      s.start_date,
      s.end_date,
      s.payment_frequency_code,
      s.cost_amount
    FROM sat_userplan_subscription s;
    """))
    star.commit()

    # 4) INSIGHTS (print)
    print("\n=== INSIGHTS (STAR) ===")

    # 4.1 Sessions by platform (Online vs Mobile App)
    # We try to use dim_channel english_description; if null, fallback to channel_code
    q_sessions_by_platform = dedent("""
    SELECT
      COALESCE(dc.english_description, fs.channel_code, 'Unknown') AS platform,
      COUNT(*) AS sessions
    FROM fact_sessions fs
    LEFT JOIN dim_channel dc ON dc.channel_code = fs.channel_code
    GROUP BY 1
    ORDER BY sessions DESC;
    """)
    print("\n1) Play sessions by platform:")
    for row in star.execute(q_sessions_by_platform).fetchall():
        print(f"   {row[0]}: {row[1]:,}")

    # 4.2 Registered users: one-time vs subscription
    # Define one-time codes set; everything else treated as subscription
    # Adjust the set below if your codes differ (e.g., 'ONE_TIME', 'ONETIME', 'SINGLE')
    q_users_payment_type = dedent("""
    WITH choice AS (
      SELECT
        user_key,
        CASE
          WHEN UPPER(payment_frequency_code) IN ('ONE_TIME','ONETIME','ONE-TIME','ONCE') THEN 'One-time'
          ELSE 'Subscription'
        END AS choice_type
      FROM fact_revenue
      GROUP BY user_key, choice_type
    )
    SELECT choice_type, COUNT(DISTINCT user_key) AS users
    FROM choice
    GROUP BY choice_type
    ORDER BY users DESC;
    """)
    print("\n2) Registered users by payment choice:")
    for row in star.execute(q_users_payment_type).fetchall():
        print(f"   {row[0]}: {row[1]:,}")

    # 4.3 Gross revenue generated
    # Approximate total revenue based on frequency and date span.
    # If end_date is NULL, assume 1 period only (conservative).
    q_gross_revenue = dedent("""
    WITH periods AS (
      SELECT
        user_plan_lk,
        payment_frequency_code,
        cost_amount,
        start_date,
        end_date,
        CASE
          WHEN payment_frequency_code IS NULL THEN 1
          WHEN UPPER(payment_frequency_code) IN ('ONE_TIME','ONETIME','ONE-TIME','ONCE')
               THEN 1
          WHEN UPPER(payment_frequency_code) IN ('MONTHLY','MO','MTH')
               THEN MAX(1,
                        CAST(ROUND(
                          (julianday(COALESCE(end_date, start_date)) - julianday(start_date)) / 30.44
                        ) AS INTEGER))
          WHEN UPPER(payment_frequency_code) IN ('WEEKLY','WK','WEEK')
               THEN MAX(1,
                        CAST(ROUND(
                          (julianday(COALESCE(end_date, start_date)) - julianday(start_date)) / 7.0
                        ) AS INTEGER))
          WHEN UPPER(payment_frequency_code) IN ('ANNUAL','YEARLY','YR','ANNUALLY')
               THEN MAX(1,
                        CAST(ROUND(
                          (julianday(COALESCE(end_date, start_date)) - julianday(start_date)) / 365.25
                        ) AS INTEGER))
          ELSE 1
        END AS periods
      FROM fact_revenue
    ),
    revenue AS (
      SELECT SUM(cost_amount * periods) AS gross_revenue
      FROM periods
    )
    SELECT COALESCE(gross_revenue, 0.0) FROM revenue;
    """)
    gross = star.execute(q_gross_revenue).fetchone()[0]
    print("\n3) Approximate gross revenue (from plans):")
    print(f"   ${gross:,.2f}")

    # Optional: save a small summary table
    star.execute("DROP TABLE IF EXISTS insight_summary;")
    star.execute(dedent("""
    CREATE TABLE insight_summary AS
    WITH
      sessions AS (
        SELECT COALESCE(dc.english_description, fs.channel_code, 'Unknown') AS platform,
               COUNT(*) AS sessions
        FROM fact_sessions fs
        LEFT JOIN dim_channel dc ON dc.channel_code = fs.channel_code
        GROUP BY 1
      ),
      users_choice AS (
        WITH choice AS (
          SELECT
            user_key,
            CASE
              WHEN UPPER(payment_frequency_code) IN ('ONE_TIME','ONETIME','ONE-TIME','ONCE') THEN 'One-time'
              ELSE 'Subscription'
            END AS choice_type
          FROM fact_revenue
          GROUP BY user_key, choice_type
        )
        SELECT choice_type, COUNT(DISTINCT user_key) AS users
        FROM choice
        GROUP BY choice_type
      ),
      gross_rev AS (
        WITH periods AS (
          SELECT
            user_plan_lk,
            payment_frequency_code,
            cost_amount,
            start_date,
            end_date,
            CASE
              WHEN payment_frequency_code IS NULL THEN 1
              WHEN UPPER(payment_frequency_code) IN ('ONE_TIME','ONETIME','ONE-TIME','ONCE')
                   THEN 1
              WHEN UPPER(payment_frequency_code) IN ('MONTHLY','MO','MTH')
                   THEN MAX(1, CAST(ROUND((julianday(COALESCE(end_date, start_date)) - julianday(start_date)) / 30.44) AS INTEGER))
              WHEN UPPER(payment_frequency_code) IN ('WEEKLY','WK','WEEK')
                   THEN MAX(1, CAST(ROUND((julianday(COALESCE(end_date, start_date)) - julianday(start_date)) / 7.0) AS INTEGER))
              WHEN UPPER(payment_frequency_code) IN ('ANNUAL','YEARLY','YR','ANNUALLY')
                   THEN MAX(1, CAST(ROUND((julianday(COALESCE(end_date, start_date)) - julianday(start_date)) / 365.25) AS INTEGER))
              ELSE 1
            END AS periods
          FROM fact_revenue
        )
        SELECT SUM(cost_amount * periods) AS gross
        FROM periods
      )
    SELECT
      (SELECT SUM(sessions) FROM sessions) AS total_sessions,
      (SELECT COALESCE(SUM(CASE WHEN platform LIKE '%Online%' THEN sessions END),0) FROM sessions) AS online_sessions,
      (SELECT COALESCE(SUM(CASE WHEN platform LIKE '%Mobile%' THEN sessions END),0) FROM sessions) AS mobile_sessions,
      (SELECT COALESCE(SUM(CASE WHEN choice_type='One-time' THEN users END),0) FROM users_choice) AS users_onetime,
      (SELECT COALESCE(SUM(CASE WHEN choice_type='Subscription' THEN users END),0) FROM users_choice) AS users_subscription,
      (SELECT gross FROM gross_rev) AS gross_revenue_usd;
    """))
    star.commit()

    print("\n[OK] STAR schema created at:", STAR_DB)
    dv.close()
    star.close()

if __name__ == "__main__":
    main()
