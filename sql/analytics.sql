-- Total processing runs
SELECT COUNT(*) AS total_runs FROM processing_runs;

-- Most frequently processed datasets
SELECT dataset_name, COUNT(*) AS run_count
FROM processing_runs
GROUP BY dataset_name
ORDER BY run_count DESC, dataset_name ASC;

-- Average rows processed per run
SELECT AVG(original_rows) AS average_original_rows,
       AVG(cleaned_rows) AS average_cleaned_rows
FROM processing_runs;

-- Recent processing activity
SELECT run_id, dataset_name, source_filename, processed_at, original_rows, cleaned_rows
FROM processing_runs
ORDER BY processed_at DESC, run_id DESC
LIMIT 20;
