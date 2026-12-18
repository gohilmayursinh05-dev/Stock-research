import sys
from pathlib import Path

import psycopg

from stock_research.config import get_settings

MIGRATIONS_DIR = Path(__file__).resolve().parents[2] / "migrations"


def get_connection() -> psycopg.Connection:
    return psycopg.connect(get_settings().database_url)


def initialize_database() -> None:
    """Apply every migration file that has not been applied yet, in filename order.

    Applied filenames are tracked in schema_migrations so re-running this command
    is safe: each migration file runs exactly once.
    """
    with get_connection() as connection:
        with connection.cursor() as cursor:
            cursor.execute(
                """
                CREATE TABLE IF NOT EXISTS schema_migrations (
                    filename TEXT PRIMARY KEY,
                    applied_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
                )
                """
            )
            cursor.execute("SELECT filename FROM schema_migrations")
            applied = {row[0] for row in cursor.fetchall()}
        connection.commit()

        for path in sorted(MIGRATIONS_DIR.glob("*.sql")):
            if path.name in applied:
                continue
            sql = path.read_text(encoding="utf-8")
            with connection.cursor() as cursor:
                cursor.execute(sql)
                cursor.execute(
                    "INSERT INTO schema_migrations (filename) VALUES (%s)",
                    (path.name,),
                )
            connection.commit()
            print(f"Applied migration: {path.name}")


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] != "init":
        raise SystemExit("Usage: python -m stock_research.db init")
    initialize_database()
    print("Database schema initialized.")
