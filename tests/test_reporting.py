"""Tests for reproducible quality reports and their exports."""

import json

import pandas as pd
import pytest
from pandas.testing import assert_frame_equal

from dq_inspector.cleaning import CleaningRules, clean_dataset
from dq_inspector.profiling import profile_dataset
from dq_inspector.reporting import build_quality_report, report_to_html, report_to_json
from dq_inspector.validation import ValidationIssue, validate_dataset


def test_complete_report_reuses_results_and_preserves_frames(monkeypatch):
    source = pd.DataFrame({"id": ["A", "B", "B"], "price": ["2", "", ""]})
    original = source.copy(deep=True)
    profile = profile_dataset(source)
    issues = validate_dataset(source)
    cleaning = clean_dataset(source, CleaningRules(numeric_fill={"price": "median"}, remove_duplicates=True))
    cleaned_original = cleaning.cleaned.copy(deep=True)
    cleaned_profile = profile_dataset(cleaning.cleaned)
    after_issues = validate_dataset(cleaning.cleaned)

    def unexpected_profile(_):
        pytest.fail("Supplied profiles should be reused")

    monkeypatch.setattr("dq_inspector.reporting.profile_dataset", unexpected_profile)
    report = build_quality_report(source, dataset_name="prices", source_filename="prices.csv",
                                  profile=profile, validation_results=issues, cleaning_result=cleaning,
                                  cleaned_profile=cleaned_profile, cleaned_validation_results=after_issues)
    assert report["overview"]["rows"] == 3
    assert report["before"]["missing_cells"] == 2
    assert report["before"]["duplicate_rows"] == 1
    assert report["after"]["rows"] == 2
    assert report["after"]["missing_cells"] == 0
    assert report["changes"]["duplicate_rows"] == -1
    assert report["validation"]["available"]
    assert report["cleaning"]["summary"]["duplicates_removed"] == 1
    assert report["cleaning"]["events"]
    assert_frame_equal(source, original)
    assert_frame_equal(cleaning.cleaned, cleaned_original)
    assert report_to_json(report) == report_to_json(report)
    assert json.loads(report_to_json(report)) == report
    report["before"]["column_profiles"][0]["name"] = "changed"
    assert profile["column_profiles"][0]["name"] == "id"


def test_optional_results_and_empty_dataset():
    report = build_quality_report(pd.DataFrame(), dataset_name="empty")
    assert report["before"]["rows"] == 0
    assert report["before"]["missing_percent"] == 0
    assert report["after"] is None
    assert report["changes"] is None
    assert report["validation"]["errors"] is None
    assert not report["cleaning"]["available"]
    assert "unavailable" in report_to_html(report)
    assert json.loads(report_to_json(report))["overview"]["dataset_name"] == "empty"


def test_empty_validation_is_available_and_cleaned_profile_can_stand_alone():
    source = pd.DataFrame({"x": ["1"]})
    report = build_quality_report(source, dataset_name="x", validation_results=[],
                                  cleaned_profile=profile_dataset(source), cleaned_validation_results=[])
    assert report["validation"]["available"]
    assert report["validation"]["errors"] == 0
    assert report["changes"]["warnings"] == 0
    assert "No validation issues reported" in report_to_html(report)


def test_html_escapes_dynamic_content_and_shows_all_issues():
    source = pd.DataFrame({"<column>": ["<script>alert(1)</script>"]})
    issues = [ValidationIssue("bad<rule>", "error", "<column>", (0,), "<b>bad</b>"),
              ValidationIssue("warning", "warning", "<column>", (0,), "A & B")]
    report = build_quality_report(source, dataset_name="<script>x</script>",
                                  source_filename='"file".csv', validation_results=issues)
    html = report_to_html(report)
    assert "<script>" not in html
    assert "&lt;script&gt;" in html
    assert "&lt;b&gt;bad&lt;/b&gt;" in html
    assert "A &amp; B" in html
    assert "&quot;file&quot;.csv" in html
    assert "bad&lt;rule&gt;" in html
    assert report["validation"]["errors"] == 1
    assert report["validation"]["warnings"] == 1
    assert len(report["validation"]["issues"]) == 2


def test_mismatched_profiles_and_invalid_severity_are_reported():
    source = pd.DataFrame({"x": ["1"]})
    with pytest.raises(ValueError, match="Source profile"):
        build_quality_report(source, dataset_name="x", profile=profile_dataset(pd.DataFrame()))
    cleaning = clean_dataset(source)
    with pytest.raises(ValueError, match="Cleaned profile"):
        build_quality_report(source, dataset_name="x", cleaning_result=cleaning,
                             cleaned_profile=profile_dataset(pd.DataFrame()))
    with pytest.raises(ValueError, match="severity"):
        build_quality_report(source, dataset_name="x", validation_results=[
            ValidationIssue("bad", "unknown", "x", (0,), "bad severity")
        ])


def test_json_handles_nonfinite_statistics():
    source = pd.DataFrame({"x": ["1"]})
    profile = profile_dataset(source)
    profile["column_profiles"][0]["numeric_stats"]["std"] = float("inf")
    report = build_quality_report(source, dataset_name="x", profile=profile)
    exported = json.loads(report_to_json(report))
    assert exported["before"]["column_profiles"][0]["numeric_stats"]["std"] is None
