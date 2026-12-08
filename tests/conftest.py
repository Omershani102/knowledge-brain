"""Shared test setup: a separate database, brain_test, on the same Postgres.

Tests are grouped in folders by package (core, maintenance, support_agent, app). This file
sits above them, so pytest puts tests/ on the import path and every folder can import
fake_services.

It is dropped and created again once per test run, and every table is emptied
before each test, so tests never see each other's data or touch the dev database.
"""

from collections.abc import Iterator

import psycopg
import pytest
from psycopg import sql
from psycopg.conninfo import conninfo_to_dict, make_conninfo
from psycopg.rows import DictRow

from knowledge_brain.core.config import get_settings
from knowledge_brain.core.db import connect, init_db

TEST_DB_NAME = "brain_test"
TABLES = ["model_calls", "gaps", "lessons", "article_versions", "proposals", "changes", "articles"]


@pytest.fixture(scope="session")
def test_db_url() -> Iterator[str]:
    dev_url = get_settings().database_url.get_secret_value()
    test_url = make_conninfo(dev_url, dbname=TEST_DB_NAME)
    assert conninfo_to_dict(test_url)["dbname"] == TEST_DB_NAME

    # CREATE DATABASE can't run inside a transaction, hence autocommit.
    with psycopg.connect(dev_url, autocommit=True) as admin:
        admin.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(TEST_DB_NAME)))
        admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(TEST_DB_NAME)))
    init_db(test_url)
    yield test_url


@pytest.fixture
def db(test_db_url: str) -> Iterator[psycopg.Connection[DictRow]]:
    with connect(test_db_url) as conn:
        conn.execute("TRUNCATE " + ", ".join(TABLES) + " RESTART IDENTITY CASCADE")
        # A standalone sequence isn't reset by TRUNCATE, so each test starts again at MAN-001.
        conn.execute("ALTER SEQUENCE manual_change_number RESTART")
        conn.commit()
        yield conn
