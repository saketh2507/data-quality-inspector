"""Integration tests for the local processing workflow."""

from io import BytesIO
import json

import pytest
from pandas.testing import assert_frame_equal

from dq_inspector.cleaning import CleaningRules
from dq_inspector.database import get_dashboard_statistics, get_processing_history, get_processing_run
from dq_inspector.ingestion import load_dataset
from dq_inspector.workflow import export_result, prepare_dataset, process_dataset


def test_integrated_pipeline_and_exports(tmp_path):
    source = BytesIO(b"id,price,email\nA,10,a@example.com\nB,,bad\nB,,bad\n")
    prepared = prepare_dataset(source, filename="orders.csv", dataset_name="Orders")
    original = prepared.source.copy(deep=True)
    db = tmp_path / "history.sqlite3"
    result = process_dataset(prepared, CleaningRules(numeric_fill={"price": "median"},
                                                     remove_duplicates=True, email_columns=("email",)),
                             database_path=db)
    assert_frame_equal(prepared.source, original)
    assert result.run_id == 1
    assert len(result.cleaning.cleaned) == 2
    assert result.report["before"]["duplicate_rows"] == 1
    assert result.report["after"]["duplicate_rows"] == 0
    assert result.report["validation"]["errors"] > 0
    assert get_processing_run(db, result.run_id).cleaning_summary["duplicates_removed"] == 1
    for fmt in ("csv", "tsv"):
        exported = load_dataset(BytesIO(export_result(result, fmt)), f"cleaned.{fmt}")
        assert len(exported) == 2
    assert json.loads(export_result(result, "json"))["overview"]["dataset_name"] == "Orders"
    assert b"Data Quality Report" in export_result(result, "html")
    with pytest.raises(ValueError, match="Export format"):
        export_result(result, "xlsx")


def test_repeated_runs_and_optional_storage(tmp_path):
    prepared = prepare_dataset(BytesIO(b"a\tb\n1\t2\n"), filename="data.tsv")
    assert process_dataset(prepared).run_id is None
    db = tmp_path / "history.sqlite3"
    first = process_dataset(prepared, database_path=db)
    second = process_dataset(prepared, database_path=db)
    assert first.run_id != second.run_id
    assert len(get_processing_history(db)) == 2
    stats = get_dashboard_statistics(db)
    assert stats["total_runs"] == 2
    assert stats["datasets_processed"] == 1
    assert stats["total_original_rows"] == 2


def test_preparation_errors_and_limits():
    with pytest.raises(ValueError, match="filename"):
        prepare_dataset(BytesIO(b"a\n1\n"))
    with pytest.raises(ValueError, match="Only"):
        prepare_dataset(BytesIO(b"a\n1\n"), filename="data.xlsx")
    with pytest.raises(ValueError, match="empty"):
        prepare_dataset(BytesIO(b""), filename="data.csv")
    with pytest.raises(ValueError, match="limit"):
        prepare_dataset(BytesIO(b"a\n1\n2\n"), filename="data.csv", max_rows=1)
    with pytest.raises(ValueError):
        prepare_dataset(BytesIO(b"a,b\n1,2,3\n4,5,6,7\n"), filename="broken.csv")
