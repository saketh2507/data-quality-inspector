CREATE TABLE IF NOT EXISTS processing_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    dataset_name TEXT NOT NULL,
    source_filename TEXT NOT NULL,
    original_rows INTEGER NOT NULL CHECK (original_rows >= 0),
    cleaned_rows INTEGER NOT NULL CHECK (cleaned_rows >= 0),
    column_count INTEGER NOT NULL CHECK (column_count >= 0),
    processed_at TEXT NOT NULL,
    validation_summary TEXT NOT NULL,
    cleaning_summary TEXT NOT NULL,
    export_details TEXT
);

CREATE INDEX IF NOT EXISTS idx_runs_dataset_name
    ON processing_runs (dataset_name);

CREATE INDEX IF NOT EXISTS idx_runs_processed_at
    ON processing_runs (processed_at DESC, run_id DESC);
