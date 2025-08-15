import os
import sqlite3
from pathlib import Path
from textwrap import dedent

DB_PATH = Path(os.getenv("FCC_DV_DB", r"C:\Users\chara\PyCharmMiscProject\FCC-assessment\data\fcc_dv.db"))

CHECKS = {
    "hub_user_count": "SELECT COUNT(*) FROM hub_user;",
    "hub_plan_count": "SELECT COUNT(*) FROM hub_plan;",
    "hub_session_count": "SELECT COUNT(*) FROM hub_session;",
    "lnk_user_plan_orphans_user": dedent("""
        SELECT COUNT(*)
        FROM lnk_user_plan l
        LEFT JOIN hub_user u ON u.user_hk = l.user_hk
        WHERE u.user_hk IS NULL;
    """),
    "lnk_user_plan_orphans_plan": dedent("""
        SELECT COUNT(*)
        FROM lnk_user_plan l
        LEFT JOIN hub_plan p ON p.plan_hk = l.plan_hk
        WHERE p.plan_hk IS NULL;
    """),
    "lnk_user_session_orphans_user": dedent("""
        SELECT COUNT(*)
        FROM lnk_user_session l
        LEFT JOIN hub_user u ON u.user_hk = l.user_hk
        WHERE u.user_hk IS NULL;
    """),
    "lnk_user_session_orphans_session": dedent("""
        SELECT COUNT(*)
        FROM lnk_user_session l
        LEFT JOIN hub_session s ON s.session_hk = l.session_hk
        WHERE s.session_hk IS NULL;
    """),
    "sat_user_profile_orphans": dedent("""
        SELECT COUNT(*)
        FROM sat_user_profile s
        LEFT JOIN hub_user h ON h.user_hk = s.user_hk
        WHERE h.user_hk IS NULL;
    """),
    "sat_plan_details_orphans": dedent("""
        SELECT COUNT(*)
        FROM sat_plan_details s
        LEFT JOIN hub_plan h ON h.plan_hk = s.plan_hk
        WHERE h.plan_hk IS NULL;
    """),
    "sat_userplan_subscription_orphans": dedent("""
        SELECT COUNT(*)
        FROM sat_userplan_subscription s
        LEFT JOIN lnk_user_plan l ON l.user_plan_lk = s.user_plan_lk
        WHERE l.user_plan_lk IS NULL;
    """),
    "sat_session_info_orphans": dedent("""
        SELECT COUNT(*)
        FROM sat_session_info s
        LEFT JOIN hub_session h ON h.session_hk = s.session_hk
        WHERE h.session_hk IS NULL;
    """),
    "neg_plan_costs": "SELECT COUNT(*) FROM sat_plan_details WHERE cost_amount < 0;",
    "bad_sessions_both_null_times": dedent("""
        SELECT COUNT(*)
        FROM sat_session_info
        WHERE start_datetime IS NULL AND end_datetime IS NULL;
    """),
}

def main():
    assert DB_PATH.exists(), f"DB not found at {DB_PATH}. Run the phase-1 loader first."
    conn = sqlite3.connect(DB_PATH)
    print(f"# DQ Report for {DB_PATH}\n")
    failures = 0
    for name, sql in CHECKS.items():
        cnt = conn.execute(sql).fetchone()[0]
        status = "OK" if cnt == 0 or name.endswith("_count") else ("FAIL" if cnt > 0 else "OK")
        print(f"{name:40} -> {cnt}   [{status}]")
        if not name.endswith("_count") and cnt > 0:
            failures += 1
    conn.close()
    print("\nSummary:", "PASS" if failures == 0 else f"FAIL ({failures} failing checks)")

if __name__ == "__main__":
    main()
