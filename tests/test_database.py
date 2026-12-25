"""Tests for local SQLite metadata storage."""

from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3

import pytest

from dq_inspector.database import (
    RunNotFoundError, StorageError, get_processing_history, get_processing_run,
    initialize_database, save_processing_run,
)


def save_run(path, **overrides):
    values = dict(dataset_name="customers", source_filename="customers.csv",
                  original_rows=10, cleaned_rows=8, column_count=5,
                  validation_summary={"errors": 2}, cleaning_summary={"rows_removed": 2})
    values.update(overrides)
    return save_processing_run(path, **values)


def test_initialize_and_save_retrieve(tmp_path):
    path = tmp_path / "quality #1.sqlite3"
    initialize_database(path)
    initialize_database(path)
    assert get_processing_history(path) == []
    run_id = save_run(path, export_details={"format": "tsv", "filename": "cleaned.tsv"})
    run = get_processing_run(path, run_id)
    assert run.dataset_name == "customers"
    assert run.source_filename == "customers.csv"
    assert (run.original_rows, run.cleaned_rows, run.column_count) == (10, 8, 5)
    assert run.validation_summary == {"errors": 2}
    assert run.cleaning_summary == {"rows_removed": 2}
    assert run.export_details == {"format": "tsv", "filename": "cleaned.tsv"}
    assert datetime.fromisoformat(run.processed_at).utcoffset() == timedelta(0)


def test_multiple_runs_history_filter_and_pagination(tmp_path):
    path = tmp_path / "runs.sqlite3"
    initialize_database(path)
    first = save_run(path, dataset_name="O'Brien")
    second = save_run(path, dataset_name="orders")
    third = save_run(path, dataset_name="O'Brien", cleaned_rows=9)
    assert len({first, second, third}) == 3
    assert [r.run_id for r in get_processing_history(path)] == [third, second, first]
    assert [r.run_id for r in get_processing_history(path, dataset_name="O'Brien")] == [third, first]
    assert [r.run_id for r in get_processing_history(path, limit=1, offset=1)] == [second]
    assert get_processing_run(path, first).cleaned_rows == 8
    assert get_processing_run(path, first).export_details is None


def test_invalid_ids_and_inputs(tmp_path):
    path = tmp_path / "runs.sqlite3"
    initialize_database(path)
    for run_id in (0, -1, True, "1", 2**63):
        with pytest.raises(ValueError, match="Run ID"):
            get_processing_run(path, run_id)
    with pytest.raises(RunNotFoundError):
        get_processing_run(path, 100)
    with pytest.raises(ValueError, match="counts"):
        save_run(path, original_rows=-1)
    with pytest.raises(ValueError, match="JSON"):
        save_run(path, validation_summary={"bad": float("nan")})
    with pytest.raises(ValueError, match="positive"):
        get_processing_history(path, limit=0)
    assert get_processing_history(path) == []


def test_database_errors_and_transaction_rollback(tmp_path):
    missing = tmp_path / "missing.sqlite3"
    with pytest.raises(StorageError):
        get_processing_history(missing)
    assert not missing.exists()
    with pytest.raises(StorageError):
        initialize_database(tmp_path / "missing_directory" / "runs.sqlite3")
    corrupt = tmp_path / "corrupt.sqlite3"
    corrupt.write_bytes(b"not a database")
    with pytest.raises(StorageError):
        initialize_database(corrupt)

    path = tmp_path / "runs.sqlite3"
    initialize_database(path)
    first = save_run(path)
    with closing(sqlite3.connect(path)) as connection:
        connection.execute("""CREATE TRIGGER reject_run BEFORE INSERT ON processing_runs
                              BEGIN SELECT RAISE(ABORT, 'test failure'); END""")
        connection.commit()
    with pytest.raises(StorageError, match="test failure"):
        save_run(path)
    assert [r.run_id for r in get_processing_history(path)] == [first]


def test_analytics_queries_execute(tmp_path):
    path = tmp_path / "analytics.sqlite3"
    initialize_database(path)
    save_run(path)
    save_run(path)
    save_run(path, dataset_name="orders", original_rows=20, cleaned_rows=18)
    sql_path = Path(__file__).resolve().parents[1] / "sql" / "analytics.sql"
    statements = [s.strip() for s in sql_path.read_text(encoding="utf-8").split(";") if s.strip()]
    with closing(sqlite3.connect(path)) as connection:
        results = [connection.execute(statement).fetchall() for statement in statements]
    assert results[0] == [(3,)]
    assert results[1][0] == ("customers", 2)
    assert results[2][0] == pytest.approx((40 / 3, 34 / 3))
    assert len(results[3]) == 3
