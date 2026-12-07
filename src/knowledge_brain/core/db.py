"""Opening database connections and creating the schema."""

from pathlib import Path

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import DictRow, dict_row

from knowledge_brain.core.config import get_settings

SCHEMA_PATH = Path(__file__).with_name("schema.sql")


def _database_url(database_url: str | None) -> str:
    # Tests pass their own URL; everything else uses the one from config.
    return database_url or get_settings().database_url.get_secret_value()


def init_db(database_url: str | None = None) -> None:
    """Create the extension, tables and view if they don't exist. Safe to run on every startup."""
    with psycopg.connect(_database_url(database_url)) as conn:
        # No parameters, so psycopg sends the file as one script with many statements.
        conn.execute(SCHEMA_PATH.read_text(encoding="utf-8"))


def connect(database_url: str | None = None) -> psycopg.Connection[DictRow]:
    """Open a connection whose rows come back as dicts and whose vector columns are numpy arrays.

    Needs init_db to have run first: register_vector looks up the vector type in the database.
    """
    conn = psycopg.connect(_database_url(database_url), row_factory=dict_row)
    register_vector(conn)
    return conn
