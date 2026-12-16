"""SQLite storage for applications. Existing databases need no migration."""

import os
import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from datetime import datetime, timezone
from pathlib import Path

from jobtrack.models import Application, Status

DEFAULT_DB_PATH = Path.home() / ".jobtrack" / "jobtrack.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS applications (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    company TEXT NOT NULL,
    role TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'linkedin',
    status TEXT NOT NULL DEFAULT 'applied',
    applied_at TEXT NOT NULL,
    last_status_change TEXT NOT NULL,
    job_url TEXT,
    job_description TEXT,
    notes TEXT
)
"""


def _path(db_path: Path | None) -> Path:
    if db_path is not None:
        return db_path
    override = os.environ.get("JOBTRACK_DB")
    return Path(override).expanduser() if override else DEFAULT_DB_PATH


@contextmanager
def _connection(db_path: Path | None) -> Iterator[sqlite3.Connection]:
    # SQLite's transaction context handles commits and rollbacks, not closing.
    with closing(sqlite3.connect(_path(db_path))) as conn, conn:
        conn.row_factory = sqlite3.Row
        yield conn


def init_db(db_path: Path | None = None) -> None:
    """Create the storage directory and table on first use."""
    path = _path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with _connection(path) as conn:
        conn.execute(SCHEMA)


def add_application(app: Application, db_path: Path | None = None) -> int:
    """
    Insert a new application and return its database id.

    The Application object is expected to have id=None
    (we let SQLite assign it). Datetimes are serialized
    to ISO 8601 strings because SQLite has no native
    datetime type.

    Uses parameterized queries (the ? placeholders) to
    protect against SQL injection - never interpolate
    user input directly into SQL.
    """
    query = """
        INSERT INTO applications (
            company, role, source, status,
            applied_at, last_status_change,
            job_url, job_description, notes
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
    """

    # The tuple order MUST match the column order above.
    # Status.value gives us the string ("applied"), not
    # "Status.APPLIED". Datetimes become ISO 8601 strings.
    values = (
        app.company,
        app.role,
        app.source,
        app.status.value,
        app.applied_at.isoformat(),
        app.last_status_change.isoformat(),
        app.job_url,
        app.job_description,
        app.notes,
    )

    with _connection(db_path) as conn:
        cursor = conn.execute(query, values)
        return cursor.lastrowid


def _row_to_application(row: sqlite3.Row) -> Application:
    """
    Convert a SQLite row into an Application object.

    SQLite gives us strings for datetimes; we parse them
    back into datetime objects. Same for status: stored
    as 'applied', restored as Status.APPLIED.

    The leading underscore in the name signals "this is
    an internal helper, don't call it from outside this
    module" - a Python convention, not enforced by the
    language but respected by convention.
    """
    return Application(
        id=row["id"],
        company=row["company"],
        role=row["role"],
        source=row["source"],
        status=Status(row["status"]),
        applied_at=datetime.fromisoformat(row["applied_at"]),
        last_status_change=datetime.fromisoformat(row["last_status_change"]),
        job_url=row["job_url"],
        job_description=row["job_description"],
        notes=row["notes"],
    )


def get_application(
    app_id: int,
    db_path: Path | None = None,
) -> Application | None:
    """
    Fetch a single application by id.

    Returns None if no application has that id. This is
    a deliberate API choice - we could raise an exception,
    but "not found" isn't really an error, it's an
    expected outcome the caller has to handle anyway.
    """
    with _connection(db_path) as conn:
        cursor = conn.execute(
            "SELECT * FROM applications WHERE id = ?",
            (app_id,),
        )
        row = cursor.fetchone()
        return _row_to_application(row) if row else None


def list_applications(
    status: Status | None = None,
    db_path: Path | None = None,
) -> list[Application]:
    """
    Return all applications, optionally filtered by status.

    Ordered by applied_at DESC so the most recent shows up
    first - that's almost always what a user wants when
    they type `jobtrack list`.
    """
    with _connection(db_path) as conn:
        if status is None:
            cursor = conn.execute("SELECT * FROM applications ORDER BY applied_at DESC")
        else:
            cursor = conn.execute(
                "SELECT * FROM applications WHERE status = ? ORDER BY applied_at DESC",
                (status.value,),
            )

        return [_row_to_application(row) for row in cursor.fetchall()]


def update_application(
    app_id: int,
    *,
    status: Status | None = None,
    job_description: str | None = None,
    db_path: Path | None = None,
) -> bool:
    """Save the supplied fields together. Description edits preserve status age."""
    if status is None and job_description is None:
        raise ValueError("Provide a status or job description.")
    with _connection(db_path) as conn:
        cursor = conn.execute(
            """
            UPDATE applications
               SET status = COALESCE(?, status),
                   last_status_change = COALESCE(?, last_status_change),
                   job_description = COALESCE(?, job_description)
             WHERE id = ?
            """,
            (
                status.value if status is not None else None,
                datetime.now(timezone.utc).isoformat() if status is not None else None,
                job_description,
                app_id,
            ),
        )
        return cursor.rowcount > 0


def update_status(app_id: int, new_status: Status, db_path: Path | None = None) -> bool:
    """Keep the original status-only Python API available."""
    return update_application(app_id, status=new_status, db_path=db_path)


def delete_application(
    app_id: int,
    db_path: Path | None = None,
) -> bool:
    """
    Remove an application from the database.

    Returns True if a row was deleted, False if no application had
    that id. Useful when the user applies twice by accident or
    wants to clean up old test entries.
    """
    with _connection(db_path) as conn:
        cursor = conn.execute(
            "DELETE FROM applications WHERE id = ?",
            (app_id,),
        )
        return cursor.rowcount > 0
