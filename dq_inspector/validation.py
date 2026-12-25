"""Read-only, configurable validation of raw datasets."""

from dataclasses import dataclass, field
import re
from typing import Literal, Mapping

import pandas as pd

from dq_inspector.profiling import (
    date_shape_mask, infer_type, missing_mask, numeric_values, value_types,
)

ExpectedType = Literal["numeric", "date", "boolean", "text"]
Severity = Literal["error", "warning"]


@dataclass(frozen=True)
class ValidationRules:
    """None enables name-based defaults. Empty tuples disable those defaults."""

    expected_types: Mapping[str, ExpectedType] = field(default_factory=dict)
    required_columns: tuple[str, ...] | None = None
    nonnegative_columns: tuple[str, ...] | None = None
    email_columns: tuple[str, ...] | None = None


@dataclass(frozen=True)
class ValidationIssue:
    """One rule violation, with zero-based row positions in the input frame."""

    rule: str
    severity: Severity
    column: str
    row_positions: tuple[int, ...]
    message: str


def column_tokens(name: str) -> set[str]:
    """Split common snake-case, spaced and camel-case column names."""
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", name)
    return set(re.findall(r"[a-z0-9]+", spaced.lower()))


def validate_dataset(
    frame: pd.DataFrame, rules: ValidationRules | None = None,
) -> list[ValidationIssue]:
    """Validate without modifying values. Missing cells are skipped except for required fields."""
    rules = rules or ValidationRules()
    names = [str(name) for name in frame.columns]
    if len(set(names)) != len(names):
        raise ValueError("Validation requires unique column names.")
    if any(kind not in {"numeric", "date", "boolean", "text"}
           for kind in rules.expected_types.values()):
        raise ValueError("Expected types must be numeric, date, boolean or text.")
    tokens = {name: column_tokens(name) for name in names}
    required = set(rules.required_columns) if rules.required_columns is not None else {
        name for name in names if "id" in tokens[name] or "identifier" in tokens[name]
    }
    nonnegative = set(rules.nonnegative_columns) if rules.nonnegative_columns is not None else {
        name for name in names if tokens[name] & {"price", "quantity", "qty"}
    }
    emails = set(rules.email_columns) if rules.email_columns is not None else {
        name for name in names if "email" in tokens[name]
    }
    issues: list[ValidationIssue] = []

    def add(rule: str, severity: Severity, column: str, mask: pd.Series, message: str) -> None:
        positions = tuple(int(i) for i in mask[mask].index)
        if positions:
            issues.append(ValidationIssue(rule, severity, column, positions, message))

    configured = required | nonnegative | emails | set(rules.expected_types)
    for name in sorted(configured - set(names)):
        severity: Severity = "error" if name in required else "warning"
        issues.append(ValidationIssue("missing_column", severity, name, (), "Configured column is absent."))

    for position, name in enumerate(names):
        series = frame.iloc[:, position].reset_index(drop=True)
        missing = missing_mask(series)
        present = ~missing
        if name in required:
            add("missing_required", "error", name, missing, "Required identifier is missing.")

        inferred = infer_type(series)
        kinds = value_types(series)
        expected = rules.expected_types.get(name)
        if expected is None:
            if tokens[name] & {"date", "datetime", "dob"}:
                expected = "date"
            elif name in nonnegative or tokens[name] & {"price", "quantity", "qty", "amount", "age", "score", "total", "count"}:
                expected = "numeric"
            elif not (tokens[name] & {"id", "identifier", "email"}):
                if inferred in {"numeric", "date", "boolean"}:
                    expected = inferred
                elif inferred == "mixed":
                    counts = kinds[present].value_counts()
                    if len(counts) and counts.iloc[0] > counts.sum() / 2:
                        expected = str(counts.index[0])

        if expected == "date":
            text = series.astype("string").str.strip()
            parsed = pd.to_datetime(text.where(date_shape_mask(series)), format="ISO8601", errors="coerce", utc=True)
            add("invalid_date", "error", name, present & parsed.isna(), "Expected a valid ISO date or timestamp.")
        if expected == "numeric" or name in nonnegative:
            numbers = numeric_values(series)
            add("invalid_numeric", "error", name, present & numbers.isna(), "Expected a finite numeric value.")
            if name in nonnegative:
                add("negative_value", "error", name, present & numbers.lt(0).fillna(False), "Value must be nonnegative.")
        if name in emails:
            valid_email = series.astype("string").str.strip().str.fullmatch(r"[^\s@]+@[^\s@.]+(?:\.[^\s@.]+)+", na=False)
            add("invalid_email", "error", name, present & ~valid_email, "Email format is invalid.")
        if expected in {"numeric", "date", "boolean"}:
            mismatch = present & kinds.ne(expected)
            if (present & kinds.eq(expected)).any():
                add("inconsistent_type", "warning", name, mismatch, "Column contains mixed value types.")
            elif expected == "boolean":
                add("invalid_boolean", "error", name, present, "Expected true or false.")
        elif inferred == "mixed" and expected is None:
            add("inconsistent_type", "warning", name, present, "Column contains mixed value types.")
    return issues
