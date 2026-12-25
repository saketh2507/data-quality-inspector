"""Tests for configurable read-only validation."""

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from dq_inspector.validation import ValidationRules, validate_dataset


def test_clean_data_has_no_issues():
    frame = pd.DataFrame({"customer_id": ["001", "002"], "signup_date": ["2024-02-29", "2024-03-01"],
                          "price": ["12.50", "0"], "quantity": ["1", "2"],
                          "email": ["a@example.com", "b@example.org"]})
    assert validate_dataset(frame) == []


def test_corrupt_values_are_reported_without_mutation():
    frame = pd.DataFrame({"customer_id": ["1", "", "3"], "date": ["2024-02-30", "bad", "2024-03-01"],
                          "price": ["-2", "oops", "inf"], "quantity": ["1", "-1", "2"],
                          "email": ["bad", "ok@example.com", ""]}, index=[8, 8, 2])
    original = frame.copy(deep=True)
    issues = validate_dataset(frame)
    lookup = {(issue.rule, issue.column): issue for issue in issues}
    assert lookup["missing_required", "customer_id"].row_positions == (1,)
    assert lookup["invalid_date", "date"].row_positions == (0, 1)
    assert lookup["invalid_numeric", "price"].row_positions == (1, 2)
    assert lookup["negative_value", "price"].row_positions == (0,)
    assert lookup["negative_value", "quantity"].row_positions == (1,)
    assert lookup["invalid_email", "email"].row_positions == (0,)
    assert lookup["inconsistent_type", "price"].severity == "warning"
    assert lookup["invalid_numeric", "price"].severity == "error"
    assert_frame_equal(frame, original)


def test_explicit_rules_and_missing_columns():
    rules = ValidationRules(expected_types={"measurement": "numeric", "absent": "date"},
                            required_columns=("key", "missing_key"),
                            nonnegative_columns=("measurement",), email_columns=("contact",))
    issues = validate_dataset(pd.DataFrame({"key": [" ", "x"], "measurement": ["-1", "bad"],
                                           "contact": ["x", "a@b.com"]}), rules)
    lookup = {(issue.rule, issue.column): issue for issue in issues}
    assert lookup["missing_column", "missing_key"].severity == "error"
    assert lookup["missing_column", "absent"].severity == "warning"
    assert lookup["missing_required", "key"].row_positions == (0,)
    assert lookup["negative_value", "measurement"].row_positions == (0,)
    assert lookup["invalid_email", "contact"].row_positions == (0,)


def test_empty_frames_and_disabled_defaults():
    assert validate_dataset(pd.DataFrame()) == []
    assert validate_dataset(pd.DataFrame(columns=["id", "date", "price"])) == []
    rules = ValidationRules(required_columns=(), nonnegative_columns=(), email_columns=())
    assert validate_dataset(pd.DataFrame({"id": [""], "email": ["bad"]}), rules) == []
    issues = validate_dataset(pd.DataFrame({"price": ["bad", "-2"]}), rules)
    assert {(i.rule, i.row_positions) for i in issues} == {
        ("invalid_numeric", (0,)), ("inconsistent_type", (0,)),
    }


def test_mixed_types_and_invalid_configuration():
    issues = validate_dataset(pd.DataFrame({"reading": ["1", "2", "oops", "4", "5"]}))
    assert any(i.rule == "inconsistent_type" and i.row_positions == (2,) for i in issues)
    with pytest.raises(ValueError, match="unique column"):
        validate_dataset(pd.DataFrame([[1, 2]], columns=["x", "x"]))
    with pytest.raises(ValueError, match="Expected types"):
        validate_dataset(pd.DataFrame(), ValidationRules(expected_types={"x": "invalid"}))
