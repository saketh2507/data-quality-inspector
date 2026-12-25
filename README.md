# Data Quality Inspector

A local Python and Streamlit application for inspecting, validating and cleaning CSV and TSV datasets. It profiles data, records cleaning decisions, generates quality reports and keeps processing history in SQLite.

## Problem and objectives

Tabular files often contain missing fields, duplicate records and inconsistent values. These issues can be difficult to identify before analysis. Data Quality Inspector provides a repeatable way to examine those issues, apply explicit cleaning rules and compare the results while preserving the original data.

## Features

- Upload CSV and TSV files and preview their contents.
- Inspect dimensions, inferred types, missing values, duplicates and column statistics.
- Review validation errors and warnings with affected row positions.
- Configure required-field removal, numeric and categorical fills, date formatting, numeric conversion, email checks and negative-value handling.
- Review before-and-after indicators, cleaning summaries and flagged or removed records.
- Download cleaned CSV or TSV data and JSON or HTML quality reports.
- View processing totals, recent activity and individual runs in SQLite history.

## Architecture

~~~text
Upload / file
    -> Ingestion -> Profiling -> Validation
    -> Configured cleaning -> After-cleaning analysis
    -> Report generation -> SQLite metadata
    -> Download data or reports
~~~

| Module | Responsibility |
| --- | --- |
| `app.py` | Streamlit interface and session state |
| `dq_inspector/ingestion.py` | Read CSV and TSV fields as raw strings |
| `dq_inspector/profiling.py` | Dimensions, type inference and column statistics |
| `dq_inspector/validation.py` | Configurable validation findings |
| `dq_inspector/cleaning.py` | Copy-based cleaning, audit events and dataset export |
| `dq_inspector/reporting.py` | Reproducible report data, JSON and HTML rendering |
| `dq_inspector/database.py` | SQLite metadata and history operations |
| `dq_inspector/workflow.py` | Coordinate preparation, processing and exports |

## Technology stack

Python 3.12, Pandas, Streamlit, SQLite through the standard-library `sqlite3` module, and Pytest. No separate database server is required.

## Windows setup

Install Python 3.12, then open PowerShell in the project directory.

~~~powershell
python --version
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
~~~

Launch the application:

~~~powershell
.\.venv\Scripts\python.exe -m streamlit run app.py
~~~

Open the local URL printed by Streamlit. Press Ctrl+C to stop the server.

Uploaded datasets and cleaning results remain in the current Streamlit session memory. Processing metadata persists in `data/quality.sqlite3`. The database stores names, counts, timestamps and summaries, not entire DataFrames. Set `DQ_INSPECTOR_DB_PATH` to use a different local database file.

## Example workflow

1. Open Upload and select `sample_data/customers.csv` or `sample_data/transactions.tsv`.
2. Review the preview, Profiling and Validation tabs.
3. In Cleaning, select the desired rules. For example, choose `age` for median filling and enable duplicate removal.
4. Select **Run cleaning and save metadata**.
5. Review the before-and-after comparison, cleaning summary and original flagged records in Results.
6. Download CSV, TSV, JSON or HTML. Open History to inspect the saved run.

Cleaning is opt-in. Row removal requires a configured rule. Validation defaults use column names and inferred types, so review findings against the dataset's intended schema.

## Demonstrated engineering activities

### 1. Build a Python application

The Streamlit interface connects ingestion, profiling, validation, cleaning, reporting and SQLite history. Processing modules can also be used independently of the interface. The synthetic samples contain deliberately imperfect records for local demonstrations.

### 2. Debug a CSV ingestion defect

A CSV with two header fields and three fields per data row exposed a real data-loss problem:

~~~csv
id,price
A,10,extra
B,20,extra
~~~

Before the fix, Pandas inferred an index containing `A` and `B`. The loaded first record had `id=10` and `price=extra`. Cleaning reset the index, discarding the identifiers.

The regression test initially failed with `DID NOT RAISE ValueError`. Ingestion now disables index inference with `index_col=False` and treats Pandas parser warnings as errors. The malformed input is rejected, and the ingestion tests passed afterward.

The regression is in `tests/test_ingestion.py` under `test_rejects_extra_fields_in_first_data_row`.

### 3. Write and execute SQLite analytics

`sql/analytics.sql` contains four queries for total runs, dataset frequency, average original and cleaned row counts, and recent activity. Execute them against temporary databases with:

~~~powershell
.\.venv\Scripts\python.exe -m scripts.verify_analytics
~~~

The verified populated example returned 3 runs, customers 2 and transactions 1, average original rows 24.3333 and average cleaned rows 23. The empty database returned 0 runs, no frequency or activity rows, and NULL averages. The script checks these results. Full SQL and actual output are in [verification evidence](docs/verification.md).

### 4. Automate the processing workflow

`prepare_dataset` loads, profiles and validates the source. `process_dataset` applies cleaning rules, profiles and validates the cleaned data, builds the report and optionally saves metadata to SQLite. `export_result` returns downloadable bytes. The UI runs processing only after form submission.

## Testing

~~~powershell
.\.venv\Scripts\python.exe -m pytest -q
~~~

The final verified run reported:

~~~text
45 passed in 46.57s
~~~

Tests cover individual modules, the integrated workflow, temporary SQLite databases, exports and Streamlit interface behavior. The interface tests exercise upload, configured cleaning and persisted history. Browser connectivity prevented a complete manual download check during final verification.

To regenerate the synthetic samples:

~~~powershell
.\.venv\Scripts\python.exe scripts/generate_samples.py --seed 42 --output-dir sample_data
~~~

## Screenshots

<img src="docs/screenshots/dashboard.png" alt="Data Quality Inspector dashboard" width="800">

*Dashboard showing processing totals and recent activity.*

<img src="docs/screenshots/profiling.png" alt="Dataset profiling view" width="800">

*Profiling summarizes dataset dimensions, missing values, duplicates and column statistics.*

<img src="docs/screenshots/validation.png" alt="Dataset validation findings" width="800">

*Validation presents errors and warnings for review before cleaning.*

<img src="docs/screenshots/cleaning-configuration.png" alt="Cleaning configuration controls" width="800">

*Cleaning rules are configured explicitly before running the workflow.*

<img src="docs/screenshots/cleaning-results.png" alt="Cleaning results and quality comparison" width="800">

*Results show the before-and-after comparison and cleaning outcomes.*

<img src="docs/screenshots/processing-history.png" alt="Saved processing history" width="800">

*History lists saved processing runs and their metadata.*

## Project structure

~~~text
csv-data-quality-tool/
├── app.py
├── dq_inspector/
│   ├── __init__.py
│   ├── ingestion.py
│   ├── profiling.py
│   ├── validation.py
│   ├── cleaning.py
│   ├── database.py
│   ├── reporting.py
│   └── workflow.py
├── sql/
│   ├── schema.sql
│   └── analytics.sql
├── sample_data/
│   ├── customers.csv
│   └── transactions.tsv
├── scripts/
│   ├── __init__.py
│   ├── generate_samples.py
│   └── verify_analytics.py
├── tests/
│   ├── test_app.py
│   ├── test_cleaning.py
│   ├── test_database.py
│   ├── test_ingestion.py
│   ├── test_profiling.py
│   ├── test_reporting.py
│   ├── test_samples.py
│   ├── test_validation.py
│   └── test_workflow.py
├── docs/
│   └── verification.md
├── .gitignore
├── requirements.txt
└── README.md
~~~

## Scope and limitations

- The interface accepts files up to 10 MB and 50,000 rows.
- Type inference is heuristic. Date validation expects ISO-style dates, and cleaning date formats are configurable.
- Unknown invalid values are flagged by default. Cleaning does not infer a correct replacement.
- Session data is not retained across sessions. Export any results you need before leaving.
- History contains metadata only, so it cannot reconstruct previous datasets or reports.

