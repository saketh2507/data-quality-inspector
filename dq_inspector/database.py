"""Local SQLite storage for processing-run metadata."""

from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3
from typing import Iterator, Mapping

SCHEMA_PATH = Path(__file__).resolve().parent.parent / "sql" / "schema.sql"


class StorageError(RuntimeError):
    """A database or schema-file operation failed."""


class RunNotFoundError(LookupError):
    """The requested processing run does not exist."""


@dataclass(frozen=True)
class ProcessingRun:
    run_id: int
    dataset_name: str
    source_filename: str
    original_rows: int
    cleaned_rows: int
    column_count: int
    processed_at: str
    validation_summary: dict
    cleaning_summary: dict
    export_details: dict | None


@contextmanager
def _connection(path: str | Path, *, create: bool = False) -> Iterator[sqlite3.Connection]:
    """Close the connection and commit or roll back the operation."""
    database = Path(path).resolve()
    # Opening in read/write mode avoids accidentally creating a database on reads.
    target = str(database) if create else database.as_uri() + "?mode=rw"
    try:
        with closing(sqlite3.connect(target, uri=not create)) as connection:
            connection.row_factory = sqlite3.Row
            with connection:
                yield connection
    except sqlite3.Error as exc:
        raise StorageError(f"SQLite operation failed for {database}: {exc}") from exc


def initialize_database(path: str | Path) -> None:
    """Create the schema if needed. The parent directory must already exist."""
    try:
        schema = SCHEMA_PATH.read_text(encoding="utf-8")
    except OSError as exc:
        raise StorageError(f"Could not read schema: {SCHEMA_PATH}") from exc
    with _connection(path, create=True) as connection:
        connection.executescript("BEGIN IMMEDIATE;\n" + schema + "\nCOMMIT;")


def _json_object(value: Mapping[str, object]) -> str:
    if not isinstance(value, Mapping):
        raise ValueError("Summaries and export details must be mappings.")
    try:
        return json.dumps(dict(value), ensure_ascii=False, allow_nan=False)
    except (TypeError, ValueError) as exc:
        raise ValueError("Summaries and export details must be JSON-serializable.") from exc


def save_processing_run(
    path: str | Path, *, dataset_name: str, source_filename: str,
    original_rows: int, cleaned_rows: int, column_count: int,
    validation_summary: Mapping[str, object], cleaning_summary: Mapping[str, object],
    export_details: Mapping[str, object] | None = None,
) -> int:
    """Insert a new run and return its ID. Initialize the database first."""
    if not isinstance(dataset_name, str) or not dataset_name.strip():
        raise ValueError("Dataset name must be a nonblank string.")
    if not isinstance(source_filename, str) or not source_filename.strip():
        raise ValueError("Source filename must be a nonblank string.")
    if any(type(count) is not int or count < 0 or count > 2**63 - 1
           for count in (original_rows, cleaned_rows, column_count)):
        raise ValueError("Row and column counts must be nonnegative SQLite integers.")
    validation = _json_object(validation_summary)
    cleaning = _json_object(cleaning_summary)
    exports = _json_object(export_details) if export_details is not None else None
    timestamp = datetime.now(timezone.utc).isoformat(timespec="microseconds")
    with _connection(path) as connection:
        cursor = connection.execute(
            """INSERT INTO processing_runs
               (dataset_name, source_filename, original_rows, cleaned_rows, column_count,
                processed_at, validation_summary, cleaning_summary, export_details)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (dataset_name, source_filename, original_rows, cleaned_rows, column_count,
             timestamp, validation, cleaning, exports),
        )
        return int(cursor.lastrowid)


def _decode_run(row: sqlite3.Row) -> ProcessingRun:
    values = dict(row)
    try:
        for key in ("validation_summary", "cleaning_summary", "export_details"):
            if values[key] is not None:
                values[key] = json.loads(values[key])
    except (ValueError, TypeError) as exc:
        raise StorageError("Stored run contains invalid JSON metadata.") from exc
    return ProcessingRun(**values)


def get_processing_history(
    path: str | Path, *, limit: int = 100, offset: int = 0, dataset_name: str | None = None,
) -> list[ProcessingRun]:
    """Return runs newest first, optionally filtered by dataset name."""
    if type(limit) is not int or not 1 <= limit <= 2**63 - 1:
        raise ValueError("Limit must be a positive SQLite integer.")
    if type(offset) is not int or not 0 <= offset <= 2**63 - 1:
        raise ValueError("Offset must be a nonnegative SQLite integer.")
    with _connection(path) as connection:
        rows = connection.execute(
            """SELECT * FROM processing_runs
               WHERE (? IS NULL OR dataset_name = ?)
               ORDER BY processed_at DESC, run_id DESC LIMIT ? OFFSET ?""",
            (dataset_name, dataset_name, limit, offset),
        ).fetchall()
        return [_decode_run(row) for row in rows]


def get_processing_run(path: str | Path, run_id: int) -> ProcessingRun:
    """Return a specific run or raise RunNotFoundError."""
    if type(run_id) is not int or not 1 <= run_id <= 2**63 - 1:
        raise ValueError("Run ID must be a positive SQLite integer.")
    with _connection(path) as connection:
        row = connection.execute(
            "SELECT * FROM processing_runs WHERE run_id = ?", (run_id,),
        ).fetchone()
        if row is None:
            raise RunNotFoundError(f"Processing run {run_id} does not exist.")
        return _decode_run(row)


def get_dashboard_statistics(path: str | Path) -> dict[str, int | float]:
    """Aggregate all runs for the dashboard, independent of history pagination."""
    with _connection(path) as connection:
        row = connection.execute(
            """SELECT COUNT(*) AS total_runs, COUNT(DISTINCT dataset_name) AS datasets_processed,
                      COALESCE(SUM(original_rows), 0) AS total_original_rows,
                      COALESCE(SUM(cleaned_rows), 0) AS total_cleaned_rows,
                      COALESCE(AVG(original_rows), 0) AS average_original_rows
               FROM processing_runs"""
        ).fetchone()
        return dict(row)
