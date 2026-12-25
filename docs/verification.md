# Final verification evidence

## Automated checks

- Baseline: 44 tests passed.
- Final: 45 tests passed in 46.57 seconds using Python 3.12 and Pytest.
- `python -m pip check` reported no broken requirements.
- Run the suite with `.\.venv\Scripts\python.exe -m pytest -q`.

## Genuine defect

Input `id,price\nA,10,extra\nB,20,extra\n` previously loaded with index `['A', 'B']` and columns containing `id=10, price=extra` for the first row. Cleaning reset the index and discarded the IDs.

The new regression test initially failed with `DID NOT RAISE ValueError`. Ingestion now disables inferred indexes and raises on Pandas parser warnings so extra fields cannot be silently truncated. The ingestion suite then passed 7 tests.

## SQL verification

Run `.\.venv\Scripts\python.exe -m scripts.verify_analytics` to execute the queries against temporary databases. The script asserts expected results. UTC timestamps vary between runs.

```sql
SELECT COUNT(*) AS total_runs FROM processing_runs;

SELECT dataset_name, COUNT(*) AS run_count
FROM processing_runs
GROUP BY dataset_name
ORDER BY run_count DESC, dataset_name ASC;

SELECT AVG(original_rows) AS average_original_rows,
       AVG(cleaned_rows) AS average_cleaned_rows
FROM processing_runs;

SELECT run_id, dataset_name, source_filename, processed_at, original_rows, cleaned_rows
FROM processing_runs
ORDER BY processed_at DESC, run_id DESC
LIMIT 20;
```

Actual empty results, in query order

```text
[(0,)]
[]
[(None, None)]
[]
```

Actual populated results, in query order

```text
[(3,)]
[('customers', 2), ('transactions', 1)]
[(24.333333333333332, 23.0)]
[(3, 'customers', 'customers.csv', '2026-12-24T12:29:36.238855+00:00', 21, 19),
 (2, 'transactions', 'transactions.csv', '2026-12-24T12:29:36.212385+00:00', 31, 30),
 (1, 'customers', 'customers.csv', '2026-12-24T12:29:36.195776+00:00', 21, 20)]
```

The three runs represent 73 original rows and 69 cleaned rows. History returns all three independent runs newest first.

## Interface verification

The Streamlit server started and printed its local URL. The browser tool timed out for both localhost and 127.0.0.1. Desktop browser accessibility capture also failed, so a complete manual browser journey could not be verified.

Streamlit AppTest verified upload, configured duplicate removal, four download controls, saved history details, and persistence in a fresh session. Workflow tests verified the bytes for CSV, TSV, JSON and HTML exports. Physical browser downloads were not verified.

## Repository status and limitations

Git reported that this directory is not a repository. Tracked files and Git status could not be established. The existing ignore rules cover the virtual environment, caches, local database files and the data directory. No commits were made.

The application limits uploads to 10 MB and 50,000 rows. Browser interaction and download handling should be checked manually before submission. A security-focused review was outside this verification.

## Submission evidence checklist

- **Build a project** — Capture the dashboard, upload/profile tabs and project tree in VS Code.
- **Debug a script** — Capture the failing regression, the ingestion fix and the passing test. Use the actual failure recorded above and the test in `tests/test_ingestion.py`.
- **Write an SQL query** — Capture the analytics SQL and output from `scripts.verify_analytics`.
- **Automate a workflow** — Capture the cleaning form, before/after results, downloads and history, plus `dq_inspector/workflow.py`.
- Capture the Codex conversation showing the phased implementation, the reproduced defect, its fix and final test output. Capture screenshots locally before submission.
