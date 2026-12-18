"""Sync the index_constituents table from stock_indices.py.

Usage:
    python scripts/sync_index_constituents.py

Run this after scripts/refresh_indices.py regenerates stock_indices.py, so
the database reflects the current official index membership. Safe to
re-run: for each index it inserts new symbols, deletes symbols that were
removed, and leaves unchanged symbols untouched (added_at is preserved).
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from stock_research.db import get_connection
from stock_research.stock_indices import INDICES


def sync_index_constituents() -> None:
    with get_connection() as connection:
        with connection.cursor() as cursor:
            total_inserted = 0
            total_deleted = 0
            for index_name, symbols in INDICES.items():
                cursor.execute(
                    """
                    INSERT INTO index_constituents (index_name, symbol)
                    SELECT %s, UNNEST(%s::text[])
                    ON CONFLICT (index_name, symbol) DO NOTHING
                    """,
                    (index_name, symbols),
                )
                total_inserted += cursor.rowcount

                cursor.execute(
                    """
                    DELETE FROM index_constituents
                    WHERE index_name = %s AND symbol != ALL(%s::text[])
                    """,
                    (index_name, symbols),
                )
                total_deleted += cursor.rowcount
        connection.commit()

    print(
        f"Synced {len(INDICES)} indices: {total_inserted} symbol(s) added, "
        f"{total_deleted} symbol(s) removed."
    )


if __name__ == "__main__":
    sync_index_constituents()
