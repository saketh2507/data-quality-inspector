"""Read-only profiling of raw tabular datasets."""

import math

import pandas as pd


def missing_mask(series: pd.Series) -> pd.Series:
    """Identify nulls and blank strings without changing the input."""
    return series.isna() | series.astype("string").str.strip().eq("").fillna(False)


def numeric_values(series: pd.Series) -> pd.Series:
    """Return finite numeric conversions, with invalid values represented as null."""
    values = pd.to_numeric(series, errors="coerce")
    finite = values.map(lambda value: pd.notna(value) and math.isfinite(float(value)))
    return values.where(finite)


def date_shape_mask(series: pd.Series) -> pd.Series:
    """Recognize ISO-style dates and timestamps, including invalid calendar dates."""
    return series.astype("string").str.strip().str.fullmatch(
        r"\d{4}-\d{2}-\d{2}(?:[T ].*)?", na=False
    )


def value_types(series: pd.Series) -> pd.Series:
    """Classify values lexically for conservative column type inference."""
    text = series.astype("string").str.strip()
    kinds = pd.Series("text", index=series.index, dtype="string")
    kinds.loc[numeric_values(text).notna()] = "numeric"
    kinds.loc[date_shape_mask(text)] = "date"
    kinds.loc[text.str.lower().isin(["true", "false"])] = "boolean"
    kinds.loc[missing_mask(series)] = "missing"
    return kinds


def infer_type(series: pd.Series) -> str:
    """Infer a type when at least 80% of present values agree."""
    counts = value_types(series).value_counts()
    counts = counts.drop(labels=["missing"], errors="ignore")
    if counts.empty:
        return "unknown"
    dominant = str(counts.index[0])
    return dominant if counts.iloc[0] / counts.sum() >= 0.8 else "mixed"


def profile_dataset(frame: pd.DataFrame, top_n: int = 5) -> dict:
    """Return dimensions and column summaries without modifying the frame."""
    if top_n < 1:
        raise ValueError("top_n must be at least 1.")
    row_count, column_count = frame.shape
    columns = []
    for position, name in enumerate(frame.columns):
        series = frame.iloc[:, position].reset_index(drop=True)
        missing = missing_mask(series)
        present = series[~missing]
        inferred = infer_type(series)
        summary = {
            "name": str(name),
            "inferred_type": inferred,
            "missing_count": int(missing.sum()),
            "missing_percent": float(missing.mean() * 100) if row_count else 0.0,
            "unique_count": int(present.nunique()),
        }
        if inferred == "numeric":
            numbers = numeric_values(present).dropna()
            summary["numeric_stats"] = {
                "mean": float(numbers.mean()) if len(numbers) else None,
                "median": float(numbers.median()) if len(numbers) else None,
                "min": float(numbers.min()) if len(numbers) else None,
                "max": float(numbers.max()) if len(numbers) else None,
                "std": float(numbers.std()) if len(numbers) > 1 else None,
            }
        elif inferred in {"text", "boolean", "mixed"}:
            counts = present.astype("string").value_counts().head(top_n)
            summary["categories"] = [
                {"value": str(value), "count": int(count)} for value, count in counts.items()
            ]
        columns.append(summary)
    duplicates = int(frame.duplicated().sum()) if column_count else max(0, row_count - 1)
    return {
        "rows": row_count,
        "columns": column_count,
        "duplicate_rows": duplicates,
        "column_profiles": columns,
    }
