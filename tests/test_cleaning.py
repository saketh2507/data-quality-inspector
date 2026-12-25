"""Tests for audited cleaning and CSV/TSV export."""

from io import BytesIO

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from dq_inspector.cleaning import CleaningRules, DateRule, clean_dataset, export_dataset
from dq_inspector.ingestion import load_dataset


@pytest.mark.parametrize(("method", "expected"), [("mean", 4), ("median", 3)])
def test_numeric_fill_uses_only_convertible_values(method, expected):
    frame = pd.DataFrame({"value": ["1", "3", "8", "", "bad"]})
    original = frame.copy(deep=True)
    result = clean_dataset(frame, CleaningRules(numeric_fill={"value": method}))
    assert result.cleaned.at[3, "value"] == expected
    assert result.cleaned.at[4, "value"] == "bad"
    assert result.summary["missing_values_handled"] == 1
    assert result.review_positions == (4,)
    assert_frame_equal(frame, original)


def test_required_fields_and_categorical_fill():
    frame = pd.DataFrame({"id": ["", "A", "B"], "group": ["", " ", "blue"]}, index=[7, 7, 9])
    result = clean_dataset(frame, CleaningRules(required_columns=("id",), categorical_fill={"group": "unknown"}))
    assert result.cleaned.to_dict("records") == [{"id": "A", "group": "unknown"}, {"id": "B", "group": "blue"}]
    assert result.review_positions == (0,)
    assert_frame_equal(result.review_rows, frame.iloc[[0]])
    assert result.summary["rows_removed"] == 1
    assert result.summary["missing_values_handled"] == 1


def test_date_and_numeric_conversion_preserve_invalid_values():
    frame = pd.DataFrame({"date": ["31/12/2024", "31/02/2024", ""], "amount": ["12.5", "bad", ""]})
    result = clean_dataset(frame, CleaningRules(date_formats={"date": DateRule("%d/%m/%Y", "%Y-%m-%d")},
                                               numeric_columns=("amount",)))
    assert result.cleaned["date"].tolist() == ["2024-12-31", "31/02/2024", ""]
    assert result.cleaned["amount"].tolist() == [12.5, "bad", ""]
    assert result.review_positions == (1,)
    assert {event.reason for event in result.events if event.invalid} == {"invalid_date", "invalid_numeric"}


@pytest.mark.parametrize("action", ["flag", "set_missing", "drop"])
def test_invalid_email_and_negative_actions(action):
    frame = pd.DataFrame({"email": ["bad", "ok@example.com"], "price": ["-2", "3"]})
    rules = CleaningRules(email_columns=("email",), invalid_email=action,
                          nonnegative_columns=("price",), negative_values=action)
    result = clean_dataset(frame, rules)
    assert result.review_positions == (0,)
    assert_frame_equal(result.review_rows, frame.iloc[[0]])
    if action == "drop":
        assert len(result.cleaned) == 1
        assert result.summary["rows_removed"] == 1
    elif action == "set_missing":
        assert pd.isna(result.cleaned.at[0, "email"])
        assert pd.isna(result.cleaned.at[0, "price"])
        assert result.summary["invalid_values_corrected"] == 2
    else:
        assert_frame_equal(result.cleaned, frame)
        assert result.summary["invalid_values_flagged"] == 2


def test_duplicate_removal_is_opt_in_and_audited():
    frame = pd.DataFrame({"id": ["A", "A", "B"], "value": ["1", "2", "3"]})
    assert len(clean_dataset(frame).cleaned) == 3
    result = clean_dataset(frame, CleaningRules(remove_duplicates=True, duplicate_columns=("id",)))
    assert result.cleaned["value"].tolist() == ["1", "3"]
    assert result.review_positions == (1,)
    assert result.summary["duplicates_removed"] == 1
    assert result.events[-1].reason == "duplicate_row"


def test_combined_cleaning_preserves_original():
    frame = pd.DataFrame({"id": ["A", "", "B", "B", "C"], "price": ["2", "4", "", "", "-1"],
                          "email": ["a@example.com", "", "bad", "bad", "c@example.com"]})
    original = frame.copy(deep=True)
    rules = CleaningRules(required_columns=("id",), numeric_fill={"price": "median"},
                          numeric_columns=("price",), email_columns=("email",),
                          nonnegative_columns=("price",), remove_duplicates=True)
    result = clean_dataset(frame, rules)
    assert result.cleaned["id"].tolist() == ["A", "B", "C"]
    assert result.summary["original_rows"] == 5
    assert result.summary["final_rows"] == 3
    assert result.summary["rows_removed"] == 2
    assert result.summary["missing_values_handled"] == 2
    assert result.summary["duplicates_removed"] == 1
    assert result.review_positions == (1, 2, 3, 4)
    assert_frame_equal(frame, original)


@pytest.mark.parametrize("file_format", ["csv", "tsv"])
def test_export_round_trip(tmp_path, file_format):
    frame = pd.DataFrame({"id": ["001"], "name": ["Lee, Sam"], "note": ["a\tb"]})
    path = tmp_path / f"cleaned.{file_format}"
    data = export_dataset(frame, file_format, path)
    assert path.read_bytes() == data
    assert_frame_equal(load_dataset(BytesIO(data), path.name), frame)


def test_empty_and_invalid_configuration():
    frame = pd.DataFrame(columns=["price"])
    result = clean_dataset(frame, CleaningRules(numeric_fill={"price": "mean"}, remove_duplicates=True))
    assert result.cleaned.empty
    assert result.summary["rows_removed"] == 0
    assert result.review_positions == ()
    no_values = clean_dataset(pd.DataFrame({"price": ["", "bad"]}), CleaningRules(numeric_fill={"price": "mean"}))
    assert no_values.cleaned["price"].tolist() == ["", "bad"]
    assert {e.reason for e in no_values.events} == {"invalid_numeric", "no_numeric_fill_available"}
    with pytest.raises(ValueError, match="absent"):
        clean_dataset(frame, CleaningRules(required_columns=("id",)))
    with pytest.raises(ValueError, match="mean or median"):
        clean_dataset(frame, CleaningRules(numeric_fill={"price": "mode"}))
    with pytest.raises(ValueError, match="Export format"):
        export_dataset(frame, "xlsx")
