"""Tests for read-only dataset profiling."""

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from dq_inspector.profiling import profile_dataset


def test_profiles_numeric_and_categorical_columns_without_mutation():
    frame = pd.DataFrame({"score": ["10", "20", "30", "", "10"],
                          "group": ["A", "B", "A", None, "A"]})
    original = frame.copy(deep=True)
    result = profile_dataset(frame, top_n=1)
    assert (result["rows"], result["columns"], result["duplicate_rows"]) == (5, 2, 1)
    score, group = result["column_profiles"]
    assert score["inferred_type"] == "numeric"
    assert score["missing_count"] == 1
    assert score["missing_percent"] == 20
    assert score["unique_count"] == 3
    assert score["numeric_stats"]["mean"] == 17.5
    assert score["numeric_stats"]["median"] == 15
    assert score["numeric_stats"]["min"] == 10
    assert score["numeric_stats"]["max"] == 30
    assert score["numeric_stats"]["std"] == pytest.approx(pd.Series([10, 20, 30, 10]).std())
    assert group["categories"] == [{"value": "A", "count": 3}]
    assert_frame_equal(frame, original)


def test_empty_and_all_missing_frames():
    assert profile_dataset(pd.DataFrame())["duplicate_rows"] == 0
    result = profile_dataset(pd.DataFrame({"empty": [], "other": []}))
    assert result["column_profiles"][0]["inferred_type"] == "unknown"
    assert result["column_profiles"][0]["missing_percent"] == 0
    missing = profile_dataset(pd.DataFrame({"x": [None, "  ", ""]}))["column_profiles"][0]
    assert missing["missing_count"] == 3
    assert missing["unique_count"] == 0


def test_inference_handles_mixed_dates_and_single_numeric():
    frame = pd.DataFrame({"mixed": ["1", "abc", "2"],
                          "date": ["2024-02-30", "2024-01-01", "2024-03-01"],
                          "single": ["4", "", ""]})
    mixed, date, single = profile_dataset(frame)["column_profiles"]
    assert mixed["inferred_type"] == "mixed"
    assert date["inferred_type"] == "date"
    assert single["numeric_stats"]["std"] is None


def test_top_n_must_be_positive():
    with pytest.raises(ValueError, match="top_n"):
        profile_dataset(pd.DataFrame(), top_n=0)
