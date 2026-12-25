"""Read CSV and TSV datasets while preserving raw field values."""

from pathlib import Path
from typing import BinaryIO, TextIO
import warnings

import pandas as pd


def load_dataset(source: str | Path | BinaryIO | TextIO, filename: str | None = None) -> pd.DataFrame:
    """Load a CSV/TSV path or stream. Streams require an explicit filename."""
    if filename is None:
        if not isinstance(source, (str, Path)):
            raise ValueError("A filename is required for stream inputs.")
        filename = str(source)

    extension = Path(filename).suffix.lower()
    delimiters = {".csv": ",", ".tsv": "\t"}
    if extension not in delimiters:
        raise ValueError("Only .csv and .tsv files are supported.")

    try:
        # Prevent Pandas from inferring an index or truncating extra fields.
        with warnings.catch_warnings():
            warnings.simplefilter("error", pd.errors.ParserWarning)
            return pd.read_csv(
                source,
                sep=delimiters[extension],
                dtype=str,
                keep_default_na=False,
                encoding="utf-8-sig",
                index_col=False,
            )
    except pd.errors.ParserWarning as exc:
        raise ValueError("Inconsistent number of fields in the dataset.") from exc
    except pd.errors.EmptyDataError as exc:
        raise ValueError("The dataset is empty or has no header.") from exc
