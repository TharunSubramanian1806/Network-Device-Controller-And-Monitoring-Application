"""Database initialization entry point for the Wireless Controller."""

import sqlite3
import sys
from pathlib import Path

from database.db import close_connection, get_connection, resolve_db_path
from database.schema import (
    create_indexes,
    create_tables,
    migrate_controller_columns,
    remove_ipam_schema,
)


def initialize_database(db_path: str | Path | None = None) -> str | Path:
    """Initialize the SQLite database and create or migrate required tables.

    Manages the transaction explicitly and closes the connection on exit.
    """
    resolved_path = resolve_db_path(db_path)
    connection: sqlite3.Connection | None = None

    try:
        connection = get_connection(resolved_path, isolation_level=None)
        connection.execute("BEGIN IMMEDIATE;")
        create_tables(connection)
        remove_ipam_schema(connection)
        migrate_controller_columns(connection)
        create_indexes(connection)
        connection.execute("COMMIT;")
        return resolved_path
    except sqlite3.Error:
        if connection is not None and connection.in_transaction:
            connection.execute("ROLLBACK;")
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
