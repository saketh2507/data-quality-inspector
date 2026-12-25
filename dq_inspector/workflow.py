"""Coordinate local data preparation and explicitly requested processing."""

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO, Literal, TextIO

import pandas as pd

from dq_inspector.cleaning import CleaningResult, CleaningRules, clean_dataset, export_dataset
from dq_inspector.database import initialize_database, save_processing_run
from dq_inspector.ingestion import load_dataset
from dq_inspector.profiling import profile_dataset
from dq_inspector.reporting import build_quality_report, report_to_html, report_to_json
from dq_inspector.validation import ValidationIssue, ValidationRules, validate_dataset


@dataclass
class PreparedDataset:
    dataset_name: str
    source_filename: str
    source: pd.DataFrame
    profile: dict
    validation: list[ValidationIssue]
    validation_rules: ValidationRules | None


@dataclass
class WorkflowResult:
    cleaning: CleaningResult
    report: dict
    run_id: int | None


def prepare_dataset(
    source: str | Path | BinaryIO | TextIO, *, filename: str | None = None,
    dataset_name: str | None = None, validation_rules: ValidationRules | None = None,
    max_rows: int | None = None,
) -> PreparedDataset:
    """Load and inspect a dataset without cleaning or storing it."""
    if filename is None:
        if not isinstance(source, (str, Path)):
            raise ValueError("A filename is required for stream inputs.")
        filename = Path(source).name
    if max_rows is not None and max_rows < 0:
        raise ValueError("max_rows must be nonnegative.")
    frame = load_dataset(source, filename)
    if max_rows is not None and len(frame) > max_rows:
        raise ValueError(f"Dataset exceeds the limit of {max_rows:,} rows.")
    name = dataset_name if dataset_name is not None else Path(filename).stem
    if not name.strip():
        raise ValueError("Dataset name must be nonblank.")
    return PreparedDataset(name, filename, frame, profile_dataset(frame),
                           validate_dataset(frame, validation_rules), validation_rules)


def process_dataset(
    prepared: PreparedDataset, rules: CleaningRules | None = None, *,
    database_path: str | Path | None = None,
) -> WorkflowResult:
    """Clean and report. When requested, persist only run metadata."""
    cleaning = clean_dataset(prepared.source, rules)
    cleaned_profile = profile_dataset(cleaning.cleaned)
    cleaned_validation = validate_dataset(cleaning.cleaned, prepared.validation_rules)
    report = build_quality_report(
        prepared.source, dataset_name=prepared.dataset_name, source_filename=prepared.source_filename,
        profile=prepared.profile, validation_results=prepared.validation, cleaning_result=cleaning,
        cleaned_profile=cleaned_profile, cleaned_validation_results=cleaned_validation,
    )
    run_id = None
    if database_path is not None:
        initialize_database(database_path)
        counts = Counter(issue.rule for issue in prepared.validation)
        run_id = save_processing_run(
            database_path, dataset_name=prepared.dataset_name, source_filename=prepared.source_filename,
            original_rows=len(prepared.source), cleaned_rows=len(cleaning.cleaned),
            column_count=prepared.source.shape[1],
            validation_summary={"errors": report["validation"]["errors"],
                                "warnings": report["validation"]["warnings"], "by_rule": dict(counts)},
            cleaning_summary=cleaning.summary,
        )
    return WorkflowResult(cleaning, report, run_id)


def export_result(result: WorkflowResult, file_format: Literal["csv", "tsv", "json", "html"]) -> bytes:
    """Return a download without writing dataset contents to disk."""
    if file_format in {"csv", "tsv"}:
        return export_dataset(result.cleaning.cleaned, file_format)
    if file_format == "json":
        return report_to_json(result.report).encode("utf-8")
    if file_format == "html":
        return report_to_html(result.report).encode("utf-8")
    raise ValueError("Export format must be csv, tsv, json or html.")
