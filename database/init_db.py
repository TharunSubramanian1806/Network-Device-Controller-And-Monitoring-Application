"""Database initialization entry point for the Wireless Controller."""

import sqlite3
import sys
from pathlib import Path

from database.db import close_connection, get_connection, resolve_db_path
from database.schema import create_tables


def initialize_database(db_path: str | Path | None = None) -> str | Path:
    """Initialize the SQLite database and create all required tables.

    Manages the transaction explicitly and closes the connection on exit.
    """
    resolved_path = resolve_db_path(db_path)
    connection: sqlite3.Connection | None = None

    try:
        connection = get_connection(resolved_path)
        create_tables(connection)
        connection.commit()
        return resolved_path
    except sqlite3.Error:
        if connection is not None:
            connection.rollback()
        raise
    finally:
        close_connection(connection)


def main() -> int:
    """CLI entry point for initializing the Wireless Controller database."""
    try:
        db_path = initialize_database()
    except sqlite3.Error as exc:
        print(f"Database initialization failed: {exc}", file=sys.stderr)
        return 1

    print(f"Database initialized successfully at: {db_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
