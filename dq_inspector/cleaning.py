"""Configurable, audited cleaning and local CSV/TSV export."""

from dataclasses import dataclass, field
from pathlib import Path
import re
from typing import Literal, Mapping

import pandas as pd

from dq_inspector.profiling import missing_mask, numeric_values

InvalidAction = Literal["flag", "set_missing", "drop"]
FillMethod = Literal["mean", "median"]


@dataclass(frozen=True)
class DateRule:
    input_format: str = "%Y-%m-%d"
    output_format: str = "%Y-%m-%d"


@dataclass(frozen=True)
class CleaningRules:
    """Only configured operations run. Row removal is always opt-in."""

    required_columns: tuple[str, ...] = ()
    numeric_fill: Mapping[str, FillMethod] = field(default_factory=dict)
    categorical_fill: Mapping[str, str] = field(default_factory=dict)
    remove_duplicates: bool = False
    duplicate_columns: tuple[str, ...] | None = None
    date_formats: Mapping[str, DateRule] = field(default_factory=dict)
    numeric_columns: tuple[str, ...] = ()
    email_columns: tuple[str, ...] = ()
    invalid_email: InvalidAction = "flag"
    nonnegative_columns: tuple[str, ...] = ()
    negative_values: InvalidAction = "flag"


@dataclass(frozen=True)
class CleaningEvent:
    row_position: int
    column: str | None
    action: str
    reason: str
    before: object = None
    after: object = None
    invalid: bool = False


@dataclass
class CleaningResult:
    cleaned: pd.DataFrame
    review_rows: pd.DataFrame
    review_positions: tuple[int, ...]
    events: list[CleaningEvent]
    summary: dict[str, int]


def _check_rules(frame: pd.DataFrame, rules: CleaningRules) -> None:
    if not frame.columns.is_unique:
        raise ValueError("Cleaning requires unique column names.")
    configured = (set(rules.required_columns) | set(rules.numeric_fill) |
                  set(rules.categorical_fill) | set(rules.date_formats) |
                  set(rules.numeric_columns) | set(rules.email_columns) |
                  set(rules.nonnegative_columns) | set(rules.duplicate_columns or ()))
    absent = configured - set(frame.columns)
    if absent:
        raise ValueError(f"Configured columns are absent: {sorted(absent)}")
    if any(method not in {"mean", "median"} for method in rules.numeric_fill.values()):
        raise ValueError("Numeric fill method must be mean or median.")
    if set(rules.numeric_fill) & set(rules.categorical_fill):
        raise ValueError("A column cannot have both numeric and categorical fills.")
    if any(not isinstance(value, str) or not value.strip() for value in rules.categorical_fill.values()):
        raise ValueError("Categorical fill values must be nonblank strings.")
    if rules.invalid_email not in {"flag", "set_missing", "drop"} or rules.negative_values not in {"flag", "set_missing", "drop"}:
        raise ValueError("Invalid-value actions must be flag, set_missing or drop.")
    if rules.duplicate_columns == ():
        raise ValueError("Duplicate columns must be None or a nonempty tuple.")


def clean_dataset(frame: pd.DataFrame, rules: CleaningRules | None = None) -> CleaningResult:
    """Clean a copy and retain original rows for every flagged or removed record."""
    rules = rules or CleaningRules()
    _check_rules(frame, rules)
    # The working index records original row positions, even with duplicate input indexes.
    work = frame.copy(deep=True).reset_index(drop=True)
    events: list[CleaningEvent] = []
    review: set[int] = set()
    removed: set[int] = set()
    object_columns: set[str] = set()

    def record(row, column, action, reason, before=None, after=None, invalid=False):
        row = int(row)
        events.append(CleaningEvent(row, column, action, reason, before, after, invalid))
        if invalid or action == "dropped":
            review.add(row)

    def assign(row, column, value):
        # Object columns can retain both raw strings and converted values.
        if column not in object_columns:
            work[column] = work[column].astype(object)
            object_columns.add(column)
        work.at[row, column] = value

    def handle_invalid(row, column, reason, action):
        before = work.at[row, column]
        if action == "drop":
            record(row, column, "dropped", reason, before, invalid=True)
            removed.add(int(row))
            work.drop(index=row, inplace=True)
        elif action == "set_missing":
            record(row, column, "set_missing", reason, before, None, True)
            assign(row, column, pd.NA)
        else:
            record(row, column, "flagged", reason, before, invalid=True)

    # Required fields are checked before fills so a configured fill cannot hide them.
    if rules.required_columns:
        missing_required = pd.DataFrame({
            col: missing_mask(work[col]) for col in rules.required_columns
        })
        for row in missing_required.index[missing_required.any(axis=1)]:
            columns = list(missing_required.columns[missing_required.loc[row]])
            record(row, None, "dropped", "missing_required: " + ", ".join(columns), invalid=True)
            removed.add(int(row))
            work.drop(index=row, inplace=True)

    numeric_checks = set(rules.numeric_columns) | set(rules.numeric_fill) | set(rules.nonnegative_columns)
    for col in sorted(numeric_checks):
        series = work[col]
        numbers = numeric_values(series)
        invalid = ~missing_mask(series) & numbers.isna()
        for row in series.index[invalid]:
            record(row, col, "flagged", "invalid_numeric", series.at[row], invalid=True)
        if col in rules.numeric_columns:
            for row in series.index[numbers.notna()]:
                before, after = series.at[row], numbers.at[row]
                if isinstance(before, str):
                    record(row, col, "converted", "numeric_conversion", before, after)
                    assign(row, col, after)

    for col, rule in rules.date_formats.items():
        series = work[col].copy()
        present = ~missing_mask(series)
        parsed = pd.to_datetime(series.where(present), format=rule.input_format, errors="coerce")
        for row in series.index[present & parsed.isna()]:
            record(row, col, "flagged", "invalid_date", series.at[row], invalid=True)
        for row in series.index[present & parsed.notna()]:
            after = parsed.at[row].strftime(rule.output_format)
            if not isinstance(series.at[row], str) or series.at[row] != after:
                record(row, col, "standardized", "date_format", series.at[row], after)
                assign(row, col, after)

    for col, method in rules.numeric_fill.items():
        series = work[col]
        missing = missing_mask(series)
        numbers = numeric_values(series).dropna()
        if numbers.empty:
            for row in series.index[missing]:
                record(row, col, "flagged", "no_numeric_fill_available", series.at[row], invalid=True)
            continue
        value = numbers.mean() if method == "mean" else numbers.median()
        for row in series.index[missing]:
            record(row, col, "filled", f"numeric_{method}", series.at[row], value)
            assign(row, col, value)

    for col, value in rules.categorical_fill.items():
        series = work[col].copy()
        for row in series.index[missing_mask(series)]:
            record(row, col, "filled", "categorical_fill", series.at[row], value)
            assign(row, col, value)

    for col in rules.email_columns:
        series = work[col].copy()
        valid = series.astype("string").str.strip().str.fullmatch(
            r"[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+", na=False
        )
        for row in series.index[~missing_mask(series) & ~valid]:
            handle_invalid(row, col, "invalid_email", rules.invalid_email)

    for col in rules.nonnegative_columns:
        numbers = numeric_values(work[col])
        for row in numbers.index[numbers.lt(0).fillna(False)]:
            handle_invalid(row, col, "negative_value", rules.negative_values)

    if rules.remove_duplicates:
        if len(work.columns):
            duplicates = work.duplicated(subset=list(rules.duplicate_columns) if rules.duplicate_columns else None)
        else:
            duplicates = pd.Series(work.index != work.index[0], index=work.index) if len(work) else pd.Series(dtype=bool)
        for row in work.index[duplicates]:
            record(row, None, "dropped", "duplicate_row")
            removed.add(int(row))
        work.drop(index=work.index[duplicates], inplace=True)

    positions = tuple(sorted(review))
    summary = {
        "original_rows": len(frame),
        "final_rows": len(work),
        "rows_removed": len(removed),
        "missing_values_handled": sum(event.action == "filled" for event in events),
        "duplicates_removed": sum(event.reason == "duplicate_row" for event in events),
        "invalid_values_flagged": sum(event.invalid and event.action == "flagged" for event in events),
        "invalid_values_corrected": sum(event.invalid and event.action == "set_missing" for event in events),
        "invalid_values_removed": sum(event.invalid and event.action == "dropped" for event in events),
    }
    return CleaningResult(work.reset_index(drop=True), frame.iloc[list(positions)].copy(deep=True),
                          positions, events, summary)


def export_dataset(
    frame: pd.DataFrame, file_format: Literal["csv", "tsv"] = "csv",
    destination: str | Path | None = None,
) -> bytes:
    """Serialize without an index, optionally writing the UTF-8 bytes to a local path."""
    if file_format not in {"csv", "tsv"}:
        raise ValueError("Export format must be csv or tsv.")
    data = frame.to_csv(index=False, sep="," if file_format == "csv" else "\t", lineterminator="\n").encode("utf-8")
    if destination is not None:
        Path(destination).write_bytes(data)
    return data
