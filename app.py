"""Local Streamlit interface for Data Quality Inspector."""

from dataclasses import replace
import os
from pathlib import Path

import pandas as pd
import streamlit as st

from dq_inspector.cleaning import CleaningRules, DateRule
from dq_inspector.database import (
    StorageError, get_dashboard_statistics, get_processing_history,
    get_processing_run, initialize_database,
)
from dq_inspector.workflow import export_result, prepare_dataset, process_dataset

DB_PATH = Path(os.environ.get(
    "DQ_INSPECTOR_DB_PATH", str(Path(__file__).resolve().parent / "data" / "quality.sqlite3"),
))
MAX_BYTES = 10 * 1024 * 1024
MAX_ROWS = 50_000
PREVIEW_ROWS = 100

st.set_page_config(page_title="Data Quality Inspector", layout="wide")
st.title("Data Quality Inspector")
st.caption("Local dataset inspection, cleaning and reporting")


def show_profile(profile):
    columns = st.columns(4)
    columns[0].metric("Rows", f"{profile['rows']:,}")
    columns[1].metric("Columns", f"{profile['columns']:,}")
    columns[2].metric("Missing cells", f"{sum(c['missing_count'] for c in profile['column_profiles']):,}")
    columns[3].metric("Duplicate rows", f"{profile['duplicate_rows']:,}")
    rows = [{key: col[key] for key in ("name", "inferred_type", "missing_count", "missing_percent", "unique_count")}
            for col in profile["column_profiles"]]
    st.dataframe(pd.DataFrame(rows), use_container_width=True, hide_index=True)
    for col in profile["column_profiles"]:
        if "numeric_stats" in col or "categories" in col:
            with st.expander(f"Statistics · {col['name']}"):
                st.json(col.get("numeric_stats", col.get("categories")))


def show_validation(prepared):
    issues = prepared.validation
    left, right = st.columns(2)
    left.metric("Error findings", sum(i.severity == "error" for i in issues))
    right.metric("Warning findings", sum(i.severity == "warning" for i in issues))
    if not issues:
        st.success("No validation findings.")
        return
    st.dataframe(pd.DataFrame([
        {"Severity": i.severity, "Rule": i.rule, "Column": i.column,
         "Affected rows": len(i.row_positions), "Message": i.message} for i in issues
    ]), use_container_width=True, hide_index=True)
    index = st.selectbox("Inspect a finding", range(len(issues)),
                         format_func=lambda i: f"{issues[i].severity} · {issues[i].rule} · {issues[i].column} · {i + 1}")
    issue = issues[index]
    if issue.row_positions:
        positions = list(issue.row_positions[:PREVIEW_ROWS])
        st.caption(f"Original zero-based row positions: {positions}" +
                   (" (first 100 shown)" if len(issue.row_positions) > PREVIEW_ROWS else ""))
        st.dataframe(prepared.source.iloc[positions], use_container_width=True)
    else:
        st.info("This finding applies to the column or schema.")


def cleaning_form(prepared, storage_ready):
    names = list(prepared.source.columns)
    with st.form("cleaning_options"):
        st.subheader("Cleaning options")
        st.caption("No changes are applied until you run the workflow. Row removal is opt-in.")
        required = st.multiselect("Drop rows missing these required fields", names)
        fill_cols = st.multiselect("Numeric columns to fill", names)
        fill_method = st.selectbox("Numeric fill method", ["median", "mean"])
        category_cols = st.multiselect("Categorical columns to fill", names)
        category_value = st.text_input("Categorical replacement", value="unknown")
        remove_duplicates = st.checkbox("Remove duplicate rows")
        duplicate_cols = st.multiselect("Compare these columns for duplicates (empty means all)", names)
        date_cols = st.multiselect("Date columns to standardize", names)
        input_format = st.text_input("Input date format", value="%Y-%m-%d")
        output_format = st.text_input("Output date format", value="%Y-%m-%d")
        numeric_cols = st.multiselect("Convert numeric columns", names)
        email_cols = st.multiselect("Email columns to check", names)
        email_action = st.selectbox("Invalid email action", ["flag", "set_missing", "drop"])
        negative_cols = st.multiselect("Nonnegative price or quantity columns", names)
        negative_action = st.selectbox("Negative value action", ["flag", "set_missing", "drop"])
        submitted = st.form_submit_button("Run cleaning and save metadata", disabled=not storage_ready)
    if not submitted:
        return None
    return CleaningRules(
        required_columns=tuple(required), numeric_fill={c: fill_method for c in fill_cols},
        categorical_fill={c: category_value for c in category_cols}, remove_duplicates=remove_duplicates,
        duplicate_columns=tuple(duplicate_cols) if duplicate_cols and remove_duplicates else None,
        date_formats={c: DateRule(input_format, output_format) for c in date_cols},
        numeric_columns=tuple(numeric_cols), email_columns=tuple(email_cols), invalid_email=email_action,
        nonnegative_columns=tuple(negative_cols), negative_values=negative_action,
    )


def show_results(result):
    report = result.report
    st.success(f"Processing run {result.run_id} saved.")
    st.subheader("Before and after")
    before, after = report["before"], report["after"]
    st.dataframe(pd.DataFrame([
        {"Indicator": key.replace("_", " ").title(), "Before": before[key], "After": after[key]}
        for key in ("rows", "columns", "missing_cells", "missing_percent", "duplicate_rows")
    ]), hide_index=True, use_container_width=True)
    st.subheader("Key findings")
    for finding in report["highlights"]:
        st.write(finding)
    st.subheader("Cleaning summary")
    st.json(result.cleaning.summary)
    with st.expander("Cleaned data preview"):
        st.dataframe(result.cleaning.cleaned.head(PREVIEW_ROWS), use_container_width=True)
    with st.expander("Original records flagged or removed"):
        st.caption(f"{len(result.cleaning.review_rows):,} records available for review.")
        st.dataframe(result.cleaning.review_rows.head(PREVIEW_ROWS), use_container_width=True)
    st.subheader("Downloads")
    for fmt, mime in (("csv", "text/csv"), ("tsv", "text/tab-separated-values"),
                      ("json", "application/json"), ("html", "text/html")):
        st.download_button(f"Download {fmt.upper()}", export_result(result, fmt),
                           file_name=f"{report['overview']['dataset_name']}.{fmt}", mime=mime,
                           key=f"download_{fmt}", on_click="ignore")


storage_ready = False
try:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    initialize_database(DB_PATH)
    storage_ready = True
except (OSError, StorageError) as exc:
    st.error(f"Local history storage is unavailable. {exc}")

dashboard, upload, profiling, validation, cleaning, results, history = st.tabs(
    ["Dashboard", "Upload", "Profiling", "Validation", "Cleaning", "Results", "History"]
)

with dashboard:
    st.header("Processing dashboard")
    if storage_ready:
        try:
            stats = get_dashboard_statistics(DB_PATH)
            metrics = st.columns(4)
            metrics[0].metric("Processing runs", stats["total_runs"])
            metrics[1].metric("Datasets processed", stats["datasets_processed"])
            metrics[2].metric("Original rows", f"{stats['total_original_rows']:,}")
            metrics[3].metric("Cleaned rows", f"{stats['total_cleaned_rows']:,}")
            st.caption(f"Average original rows per run · {stats['average_original_rows']:,.1f}")
            recent = get_processing_history(DB_PATH, limit=10)
            st.subheader("Recent activity")
            if recent:
                st.dataframe(pd.DataFrame([{
                    "Run": r.run_id, "Dataset": r.dataset_name, "Processed (UTC)": r.processed_at,
                    "Original rows": r.original_rows, "Cleaned rows": r.cleaned_rows,
                } for r in recent]), hide_index=True, use_container_width=True)
            else:
                st.info("No processing runs yet. Upload a dataset to begin.")
        except StorageError as exc:
            st.error(str(exc))

with upload:
    st.header("Upload a dataset")
    uploaded = st.file_uploader("Choose a CSV or TSV file", type=["csv", "tsv"])
    st.caption("Local limits · 10 MB and 50,000 rows. Uploads remain in this session.")
    if uploaded is None:
        for key in ("upload_signature", "prepared", "workflow_result", "upload_error"):
            st.session_state.pop(key, None)
        st.info("Choose a file to inspect its contents.")
    else:
        if uploaded.size > MAX_BYTES:
            signature = (uploaded.name, uploaded.size, "oversized")
            content = None
        else:
            content = uploaded.getvalue()
            signature = (uploaded.name, uploaded.size, hash(content))
        if st.session_state.get("upload_signature") != signature:
            st.session_state["upload_signature"] = signature
            st.session_state.pop("workflow_result", None)
            st.session_state.pop("upload_error", None)
            st.session_state["prepared"] = None
            st.session_state["dataset_label"] = Path(uploaded.name).stem
            if content is None:
                st.session_state["upload_error"] = "File exceeds the 10 MB limit."
            else:
                from io import BytesIO
                try:
                    st.session_state["prepared"] = prepare_dataset(
                        BytesIO(content), filename=uploaded.name, max_rows=MAX_ROWS,
                    )
                except (ValueError, OSError, MemoryError) as exc:
                    st.session_state["upload_error"] = f"Could not read dataset: {exc}"
        if st.session_state.get("upload_error"):
            st.error(st.session_state["upload_error"])
        prepared = st.session_state.get("prepared")
        if prepared is not None:
            st.text_input("Dataset name", key="dataset_label")
            st.caption(f"{uploaded.name} · {uploaded.size:,} bytes · "
                       f"{len(prepared.source):,} rows · {prepared.source.shape[1]} columns")
            st.dataframe(prepared.source.head(PREVIEW_ROWS), use_container_width=True)

prepared = st.session_state.get("prepared")
with profiling:
    st.header("Dataset profile")
    if prepared is None:
        st.info("Upload a dataset to view its profile.")
    else:
        show_profile(prepared.profile)

with validation:
    st.header("Validation findings")
    if prepared is None:
        st.info("Upload a dataset to view validation findings.")
    else:
        show_validation(prepared)

with cleaning:
    st.header("Configure and run")
    if prepared is None:
        st.info("Upload a dataset to configure cleaning.")
    else:
        rules = cleaning_form(prepared, storage_ready)
        if rules is not None:
            try:
                named = replace(prepared, dataset_name=st.session_state.get("dataset_label", "").strip())
                if not named.dataset_name:
                    raise ValueError("Dataset name must be nonblank.")
                with st.spinner("Processing dataset…"):
                    result = process_dataset(named, rules, database_path=DB_PATH)
                st.session_state["workflow_result"] = result
                st.rerun()
            except (ValueError, OSError, StorageError, MemoryError) as exc:
                st.error(f"Processing failed: {exc}")

with results:
    st.header("Results and reports")
    result = st.session_state.get("workflow_result")
    if result is None:
        st.info("Run cleaning to generate a report and downloads.")
    else:
        show_results(result)

with history:
    st.header("Processing history")
    if storage_ready:
        try:
            runs = get_processing_history(DB_PATH, limit=100)
            if not runs:
                st.info("No saved runs yet.")
            else:
                st.caption("Latest 100 runs")
                st.dataframe(pd.DataFrame([{
                    "Run": r.run_id, "Dataset": r.dataset_name, "Source": r.source_filename,
                    "Processed (UTC)": r.processed_at, "Original rows": r.original_rows,
                    "Cleaned rows": r.cleaned_rows,
                } for r in runs]), hide_index=True, use_container_width=True)
                run_id = st.selectbox("Inspect a run", [r.run_id for r in runs])
                run = get_processing_run(DB_PATH, run_id)
                st.write("Validation summary")
                st.json(run.validation_summary)
                st.write("Cleaning summary")
                st.json(run.cleaning_summary)
                if run.export_details is not None:
                    st.write("Export details")
                    st.json(run.export_details)
        except StorageError as exc:
            st.error(str(exc))
