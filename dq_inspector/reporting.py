"""Build and export reproducible, UI-independent data quality reports."""

from collections import Counter
from copy import deepcopy
from dataclasses import asdict
from html import escape
import json
import math
from typing import Sequence

import pandas as pd

from dq_inspector.cleaning import CleaningResult
from dq_inspector.profiling import profile_dataset
from dq_inspector.validation import ValidationIssue


def _profile_section(profile: dict) -> dict:
    columns = deepcopy(profile["column_profiles"])
    missing = sum(column["missing_count"] for column in columns)
    cells = profile["rows"] * profile["columns"]
    return {
        "rows": profile["rows"],
        "columns": profile["columns"],
        "missing_cells": missing,
        "missing_percent": 100 * missing / cells if cells else 0.0,
        "duplicate_rows": profile["duplicate_rows"],
        "column_profiles": columns,
    }


def _validation_section(issues: Sequence[ValidationIssue] | None) -> dict:
    if issues is None:
        return {"available": False, "errors": None, "warnings": None, "issues": []}
    items = []
    for issue in issues:
        if issue.severity not in {"error", "warning"}:
            raise ValueError(f"Unknown validation severity: {issue.severity}")
        item = asdict(issue)
        item["row_positions"] = list(issue.row_positions)
        items.append(item)
    return {
        "available": True,
        "errors": sum(item["severity"] == "error" for item in items),
        "warnings": sum(item["severity"] == "warning" for item in items),
        "issues": items,
    }


def build_quality_report(
    source: pd.DataFrame, *, dataset_name: str, source_filename: str | None = None,
    profile: dict | None = None,
    validation_results: Sequence[ValidationIssue] | None = None,
    cleaning_result: CleaningResult | None = None,
    cleaned_profile: dict | None = None,
    cleaned_validation_results: Sequence[ValidationIssue] | None = None,
) -> dict:
    """Combine existing results. Compute profiles only when they are unavailable."""
    before_profile = profile if profile is not None else profile_dataset(source)
    if (before_profile["rows"], before_profile["columns"]) != source.shape:
        raise ValueError("Source profile dimensions do not match the source dataset.")
    before = _profile_section(before_profile)
    after = None
    if cleaning_result is not None:
        cleaned = cleaning_result.cleaned
        after_profile = cleaned_profile if cleaned_profile is not None else profile_dataset(cleaned)
        if (after_profile["rows"], after_profile["columns"]) != cleaned.shape:
            raise ValueError("Cleaned profile dimensions do not match the cleaned dataset.")
        after = _profile_section(after_profile)
    elif cleaned_profile is not None:
        after = _profile_section(cleaned_profile)

    validation = _validation_section(validation_results)
    after_validation = _validation_section(cleaned_validation_results)
    cleaning = {"available": False, "summary": None, "actions": [], "events": []}
    if cleaning_result is not None:
        events = [
            {"row_position": event.row_position, "column": event.column,
             "action": event.action, "reason": event.reason, "invalid": event.invalid}
            for event in cleaning_result.events
        ]
        counts = Counter((event["action"], event["reason"]) for event in events)
        cleaning = {
            "available": True,
            "summary": deepcopy(cleaning_result.summary),
            "actions": [{"action": action, "reason": reason, "count": count}
                        for (action, reason), count in sorted(counts.items())],
            "events": events,
        }

    changes = None
    if after is not None:
        changes = {
            key: after[key] - before[key]
            for key in ("rows", "columns", "missing_cells", "missing_percent", "duplicate_rows")
        }
        if validation["available"] and after_validation["available"]:
            changes.update({key: after_validation[key] - validation[key] for key in ("errors", "warnings")})

    highlights = []
    if validation["available"]:
        for key in ("errors", "warnings"):
            if validation[key]:
                highlights.append(f"{validation[key]} validation {key}.")
        priority = sorted(validation["issues"], key=lambda issue: (
            issue["severity"] != "error", -max(1, len(issue["row_positions"])),
            issue["rule"], issue["column"],
        ))
        for issue in priority[:3]:
            count = len(issue["row_positions"])
            location = f"{count} affected rows" if count else "column-level finding"
            highlights.append(f"{issue['severity']}: {issue['rule']} in {issue['column']} ({location}).")
    if before["missing_cells"]:
        highlights.append(f"{before['missing_cells']} missing cells in the source dataset.")
    if before["duplicate_rows"]:
        highlights.append(f"{before['duplicate_rows']} duplicate source rows.")
    if not validation["available"]:
        highlights.append("Validation results are unavailable.")
    if not highlights:
        highlights.append("No issues identified by the supplied results.")

    return {
        "report_version": 1,
        "overview": {"dataset_name": dataset_name, "source_filename": source_filename,
                     "rows": before["rows"], "columns": before["columns"]},
        "highlights": highlights,
        "before": before,
        "after": after,
        "changes": changes,
        "validation": validation,
        "validation_after": after_validation,
        "cleaning": cleaning,
    }


def _json_safe(value):
    """Represent non-finite statistical values as null in exported reports."""
    if isinstance(value, float) and not math.isfinite(value):
        return None
    if isinstance(value, dict):
        return {key: _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


def report_to_json(report: dict) -> str:
    """Serialize a report as readable, strict JSON."""
    return json.dumps(_json_safe(report), ensure_ascii=False, indent=2, allow_nan=False)


def _display(value) -> str:
    if value is None:
        return "—"
    if isinstance(value, float):
        return f"{value:.2f}" if math.isfinite(value) else "—"
    if isinstance(value, (dict, list, tuple)):
        return json.dumps(_json_safe(value), ensure_ascii=False)
    return str(value)


def _table(headers, rows) -> str:
    head = "".join(f"<th>{escape(str(header))}</th>" for header in headers)
    body = "".join(
        "<tr>" + "".join(f"<td>{escape(_display(cell), quote=True)}</td>" for cell in row) + "</tr>"
        for row in rows
    )
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>"


def _profile_html(section: dict) -> str:
    indicators = ("rows", "columns", "missing_cells", "missing_percent", "duplicate_rows")
    parts = [_table(("Indicator", "Value"), ((key, section[key]) for key in indicators))]
    parts.append("<h3>Column profiles</h3>")
    parts.append(_table(
        ("Column", "Type", "Missing", "Missing %", "Unique", "Numeric statistics", "Top categories"),
        ((col["name"], col["inferred_type"], col["missing_count"], col["missing_percent"],
          col["unique_count"], col.get("numeric_stats"), col.get("categories"))
         for col in section["column_profiles"]),
    ))
    return "".join(parts)


def _validation_html(section: dict) -> str:
    if not section["available"]:
        return "<p>Validation results unavailable.</p>"
    summary = _table(("Errors", "Warnings"), [(section["errors"], section["warnings"])])
    if not section["issues"]:
        return summary + "<p>No validation issues reported.</p>"
    return summary + _table(
        ("Severity", "Rule", "Column", "Row positions", "Message"),
        ((i["severity"], i["rule"], i["column"], i["row_positions"], i["message"])
         for i in section["issues"]),
    )


def report_to_html(report: dict) -> str:
    """Render a standalone HTML document with escaped dynamic content."""
    overview = report["overview"]
    parts = [
        "<!doctype html><html lang=\"en\"><head><meta charset=\"utf-8\">",
        "<title>Data Quality Report</title><style>",
        "body{font-family:system-ui,sans-serif;max-width:1100px;margin:2rem auto;padding:0 1rem;color:#243247}",
        "table{border-collapse:collapse;width:100%;margin:1rem 0;overflow-wrap:anywhere}",
        "th,td{border:1px solid #cbd5e1;padding:.5rem;text-align:left;vertical-align:top}",
        "th{background:#e2e8f0}h2{margin-top:2rem}li{margin:.3rem 0}",
        "</style></head><body><h1>Data Quality Report</h1>",
        _table(("Overview", "Value"), ((key, overview[key]) for key in
               ("dataset_name", "source_filename", "rows", "columns"))),
        "<h2>Key findings</h2><ul>",
        "".join(f"<li>{escape(str(item), quote=True)}</li>" for item in report["highlights"]),
        "</ul><h2>Before cleaning</h2>",
        _profile_html(report["before"]),
        "<h2>Validation findings</h2>",
        _validation_html(report["validation"]),
        "<h2>Cleaning outcomes</h2>",
    ]
    cleaning = report["cleaning"]
    if cleaning["available"]:
        parts.append(_table(("Summary", "Count"), cleaning["summary"].items()))
        parts.append(_table(("Action", "Reason", "Count"),
                            ((a["action"], a["reason"], a["count"]) for a in cleaning["actions"])))
        if cleaning["events"]:
            parts.append("<h3>Cleaning audit</h3>")
            parts.append(_table(("Row position", "Column", "Action", "Reason", "Invalid"),
                                ((e["row_position"], e["column"], e["action"], e["reason"], e["invalid"])
                                 for e in cleaning["events"])))
    else:
        parts.append("<p>Cleaning results unavailable.</p>")
    parts.append("<h2>After cleaning</h2>")
    parts.append(_profile_html(report["after"]) if report["after"] is not None
                 else "<p>Cleaned profile unavailable.</p>")
    if report["changes"] is not None:
        parts.append("<h3>Change from before</h3>")
        parts.append(_table(("Indicator", "Change"), report["changes"].items()))
    parts.append("<h3>Validation after cleaning</h3>")
    parts.append(_validation_html(report["validation_after"]))
    parts.append("</body></html>")
    return "".join(parts)
