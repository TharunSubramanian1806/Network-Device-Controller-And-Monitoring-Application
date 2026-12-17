"""Controller event log query and recording service."""

from dataclasses import dataclass
from pathlib import Path
import sqlite3

from controller.db_session import run_read_tx, run_write_tx
from database.event_logs import count_events, create_event_log, query_events


@dataclass(frozen=True, slots=True)
class EventRecord:
    """Immutable view of a controller or device event log entry."""

    event_id: int
    device_id: int | None
    event_type: str
    message: str
    created_at: str | None


def _row_to_event(row: sqlite3.Row) -> EventRecord:
    """Convert a sqlite3.Row from event_logs to EventRecord."""
    return EventRecord(
        event_id=int(row["event_id"]),
        device_id=int(row["device_id"]) if row["device_id"] is not None else None,
        event_type=str(row["event_type"]),
        message=str(row["message"]),
        created_at=row["created_at"],
    )


class EventService:
    """Service for recording and querying controller/device event logs."""

    def __init__(self, db_path: str | Path | None = None) -> None:
        self._db_path = db_path

    def log_event(
        self,
        event_type: str,
        message: str,
        device_id: int | None = None,
    ) -> int:
        """Persist a single event log entry in SQLite."""

        def _write(conn: sqlite3.Connection) -> int:
            return create_event_log(
                conn,
                event_type=event_type,
                message=message,
                device_id=device_id,
            )

        return run_write_tx(self._db_path, _write)

    def get_events(
        self,
        device_id: int | None = None,
        event_type: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> tuple[list[EventRecord], int]:
        """Return paginated newest-first event records and total matching count."""

        def _read(conn: sqlite3.Connection) -> tuple[list[EventRecord], int]:
            rows = query_events(
                conn,
                device_id=device_id,
                event_type=event_type,
                limit=limit,
                offset=offset,
            )
            total = count_events(conn, device_id=device_id, event_type=event_type)
            return [_row_to_event(row) for row in rows], total

        return run_read_tx(self._db_path, _read)
