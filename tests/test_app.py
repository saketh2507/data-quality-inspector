"""Streamlit entry-point smoke test using isolated local storage."""

from pathlib import Path

from streamlit.testing.v1 import AppTest

from dq_inspector.database import get_processing_history


def test_app_starts_with_empty_history(tmp_path, monkeypatch):
    monkeypatch.setenv("DQ_INSPECTOR_DB_PATH", str(tmp_path / "ui.sqlite3"))
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    app = AppTest.from_file(str(app_path)).run(timeout=30)
    assert not app.exception
    assert [tab.label for tab in app.tabs] == [
        "Dashboard", "Upload", "Profiling", "Validation", "Cleaning", "Results", "History",
    ]
    assert app.metric[0].value == "0"


def test_upload_and_process_in_interface(tmp_path, monkeypatch):
    database = tmp_path / "ui.sqlite3"
    monkeypatch.setenv("DQ_INSPECTOR_DB_PATH", str(database))
    app_path = Path(__file__).resolve().parents[1] / "app.py"
    app = AppTest.from_file(str(app_path)).run(timeout=30)
    app.file_uploader[0].set_value(("orders.csv", b"id,price\nA,10\nB,-1\nB,-1\n", "text/csv")).run(timeout=30)
    assert not app.exception
    next(box for box in app.checkbox if box.label == "Remove duplicate rows").check()
    submit = next(button for button in app.button if button.label == "Run cleaning and save metadata")
    submit.click().run(timeout=30)
    assert not app.exception
    assert len(get_processing_history(database)) == 1
    assert get_processing_history(database)[0].cleaning_summary["duplicates_removed"] == 1
    assert len(app.get("download_button")) == 4
    app.run(timeout=30)
    assert len(get_processing_history(database)) == 1
    fresh = AppTest.from_file(str(app_path)).run(timeout=30)
    assert not fresh.exception
    assert fresh.selectbox[0].value == get_processing_history(database)[0].run_id
    assert any("duplicates_removed" in item.value for item in fresh.json)
