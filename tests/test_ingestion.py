"""Tests for CSV and TSV ingestion."""

from io import BytesIO, StringIO

import pytest

from dq_inspector.ingestion import load_dataset


def test_rejects_extra_fields_in_first_data_row():
    with pytest.raises(ValueError, match="fields"):
        load_dataset(BytesIO(b"id,price\nA,10,extra\nB,20,extra\n"), "malformed.csv")


def test_csv_path_preserves_raw_values(tmp_path):
    path = tmp_path / "customers.csv"
    path.write_text("id,age,date\n001,,2024-02-30\n002,unknown,NA\n", encoding="utf-8")
    frame = load_dataset(path)
    assert frame.to_dict("records") == [
        {"id": "001", "age": "", "date": "2024-02-30"},
        {"id": "002", "age": "unknown", "date": "NA"},
    ]


def test_tsv_binary_upload():
    frame = load_dataset(BytesIO(b"id\tamount\n1\t-4.5\n"), "data.TSV")
    assert frame.to_dict("records") == [{"id": "1", "amount": "-4.5"}]


def test_csv_quoted_field_and_bom():
    frame = load_dataset(BytesIO('\ufeffname,city\n"Lee, Sam",Boston\n'.encode()), "data.csv")
    assert frame.iloc[0].tolist() == ["Lee, Sam", "Boston"]


def test_rejects_unsupported_extension():
    with pytest.raises(ValueError, match="Only .csv and .tsv"):
        load_dataset(StringIO("a\n1\n"), "data.xlsx")


def test_stream_requires_filename():
    with pytest.raises(ValueError, match="filename is required"):
        load_dataset(StringIO("a\n1\n"))


def test_empty_file_has_clear_error():
    with pytest.raises(ValueError, match="empty or has no header"):
        load_dataset(StringIO(""), "data.csv")
