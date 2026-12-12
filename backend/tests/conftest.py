"""Integration-test fixtures: a real MySQL database, reset before every test.

Needs DB_HOST, DB_USER, DB_PASSWORD and DB_NAME pointing at a throwaway
database (CI starts a MySQL service container for this).
"""
import os
import sys
from pathlib import Path

import mysql.connector
import pytest
from fastapi.testclient import TestClient

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

TABLES = ["votes", "answers", "questions", "users"]


def db_conn():
    return mysql.connector.connect(
        host=os.environ.get("DB_HOST", "127.0.0.1"),
        port=int(os.environ.get("DB_PORT", "3306")),
        user=os.environ["DB_USER"],
        password=os.environ["DB_PASSWORD"],
        database=os.environ["DB_NAME"],
    )


@pytest.fixture(scope="session", autouse=True)
def schema():
    """Create the tables from schema.sql once per test run."""
    sql = (BACKEND / "database" / "schema.sql").read_text()
    conn = db_conn()
    cur = conn.cursor()
    cur.execute("SET FOREIGN_KEY_CHECKS=0")
    for table in TABLES:
        cur.execute(f"DROP TABLE IF EXISTS {table}")
    cur.execute("SET FOREIGN_KEY_CHECKS=1")
    for statement in sql.split(";"):
        statement = statement.strip()
        # schema.sql creates and selects its own database; tests use DB_NAME
        if not statement or statement.upper().startswith(("CREATE DATABASE", "USE ")):
            continue
        cur.execute(statement)
    conn.commit()
    cur.close()
    conn.close()


@pytest.fixture(autouse=True)
def clean_tables(schema):
    conn = db_conn()
    cur = conn.cursor()
    cur.execute("SET FOREIGN_KEY_CHECKS=0")
    for table in TABLES:
        cur.execute(f"TRUNCATE TABLE {table}")
    cur.execute("SET FOREIGN_KEY_CHECKS=1")
    conn.commit()
    cur.close()
    conn.close()


@pytest.fixture
def client():
    import main
    with TestClient(main.app) as c:
        yield c


@pytest.fixture
def db():
    conn = db_conn()
    yield conn
    conn.close()


def make_user(client, name="alice"):
    """Sign up and log in; return (auth headers, user id)."""
    client.post("/signup", json={"username": name, "email": f"{name}@example.com",
                                 "password": "correct-horse"})
    resp = client.post("/login", json={"email": f"{name}@example.com",
                                       "password": "correct-horse"})
    data = resp.json()
    return {"Authorization": data["token"]}, data["user_id"]
