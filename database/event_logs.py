"""Database operations for the event_logs table."""

import sqlite3

_SELECT_EVENT_COLUMNS = (
    "SELECT event_id, device_id, event_type, message, created_at FROM event_logs"
)


def _fetch_events(
    connection: sqlite3.Connection,
    where_clause: str = "",
    params: tuple[object, ...] = (),
    limit: int | None = None,
) -> list[sqlite3.Row]:
    """Execute a parameterized event log query with optional WHERE and LIMIT."""
    query_parts = [_SELECT_EVENT_COLUMNS]
    query_params = list(params)

    if where_clause:
        query_parts.append(where_clause)

    query_parts.append("ORDER BY event_id ASC")

    if limit is not None:
        query_parts.append("LIMIT ?")
        query_params.append(limit)

    query = " ".join(query_parts) + ";"
    cursor = connection.execute(query, query_params)
    return cursor.fetchall()


def create_event_log(
    connection: sqlite3.Connection,
    event_type: str,
    message: str,
    device_id: int | None = None,
) -> int:
    """Insert a device or controller-wide event log and return its event_id."""
    cursor = connection.execute(
        """
        INSERT INTO event_logs (device_id, event_type, message)
        VALUES (?, ?, ?);
        """,
        (device_id, event_type, message),
    )
    return int(cursor.lastrowid)


def get_event_log_by_id(
    connection: sqlite3.Connection,
    event_id: int,
) -> sqlite3.Row | None:
    """Retrieve a single event log entry by event_id."""
    cursor = connection.execute(
        """
        SELECT event_id, device_id, event_type, message, created_at
        FROM event_logs
        WHERE event_id = ?;
        """,
        (event_id,),
    )
    return cursor.fetchone()


def get_events_by_device(
    connection: sqlite3.Connection,
    device_id: int,
    limit: int | None = None,
) -> list[sqlite3.Row]:
    """Retrieve event logs for a specific device ordered oldest to newest."""
    return _fetch_events(
        connection,
        where_clause="WHERE device_id = ?",
        params=(device_id,),
        limit=limit,
    )


def get_controller_events(
    connection: sqlite3.Connection,
    limit: int | None = None,
) -> list[sqlite3.Row]:
    """Retrieve controller-wide events (where device_id IS NULL)."""
    return _fetch_events(
        connection,
        where_clause="WHERE device_id IS NULL",
        limit=limit,
    )


def list_events(
    connection: sqlite3.Connection,
    limit: int | None = None,
) -> list[sqlite3.Row]:
    """Retrieve all event logs ordered by event_id."""
    return _fetch_events(connection, limit=limit)


def _build_event_filters(
    device_id: int | None = None,
    event_type: str | None = None,
) -> tuple[str, list[object]]:
    """Build parameterized WHERE clause and parameter list for event queries."""
    clauses: list[str] = []
    params: list[object] = []

    if device_id is not None:
        clauses.append("device_id = ?")
        params.append(device_id)
    if event_type is not None:
        clauses.append("event_type = ?")
        params.append(event_type)

    where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return where_sql, params


def query_events(
    connection: sqlite3.Connection,
    device_id: int | None = None,
    event_type: str | None = None,
    limit: int = 100,
    offset: int = 0,
) -> list[sqlite3.Row]:
    """Retrieve paginated event logs newest-first with optional filters."""
    where_sql, params = _build_event_filters(device_id=device_id, event_type=event_type)
    query = (
        f"{_SELECT_EVENT_COLUMNS} {where_sql} "
        "ORDER BY event_id DESC LIMIT ? OFFSET ?;"
    )
    params.extend([limit, offset])
    return connection.execute(query, params).fetchall()


def count_events(
    connection: sqlite3.Connection,
    device_id: int | None = None,
    event_type: str | None = None,
) -> int:
    """Count total event log rows matching optional filters."""
    where_sql, params = _build_event_filters(device_id=device_id, event_type=event_type)
    row = connection.execute(
        f"SELECT COUNT(*) AS total FROM event_logs {where_sql};",
        params,
    ).fetchone()
    return int(row["total"]) if row is not None else 0
