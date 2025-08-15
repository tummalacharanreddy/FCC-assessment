import sqlite3
import pytest

@pytest.fixture(scope="module")
def conn():
    # Create an in-memory SQLite DB
    connection = sqlite3.connect(":memory:")

    # Create a small table
    connection.execute("""
    CREATE TABLE hub_user (
        user_hk TEXT PRIMARY KEY,
        user_id TEXT NOT NULL
    )
    """)

    # Insert a single row
    connection.execute("INSERT INTO hub_user VALUES ('HK1', 'U1')")
    connection.commit()

    yield connection

    connection.close()

def exists(conn, table):
    try:
        conn.execute(f"SELECT 1 FROM {table} LIMIT 1")
        return True
    except Exception:
        return False

def count(conn, table):
    return conn.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0]

def test_hub_user_exists(conn):
    assert exists(conn, "hub_user"), "hub_user table is missing"

def test_hub_user_not_empty(conn):
    assert count(conn, "hub_user") > 0, "hub_user should not be empty"
