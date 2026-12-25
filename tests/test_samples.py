"""Verify repeatability and intentional defects in synthetic samples."""

import csv

from scripts.generate_samples import generate_samples


def test_samples_are_repeatable_and_contain_quality_issues(tmp_path):
    first, second = tmp_path / "first", tmp_path / "second"
    generate_samples(first, seed=42)
    generate_samples(second, seed=42)
    for name, delimiter in [("customers.csv", ","), ("transactions.tsv", "\t")]:
        assert (first / name).read_bytes() == (second / name).read_bytes()
        with (first / name).open(encoding="utf-8", newline="") as handle:
            rows = list(csv.reader(handle, delimiter=delimiter))[1:]
        assert len({tuple(row) for row in rows}) < len(rows)
        assert any("" in row for row in rows)
        if name == "customers.csv":
            assert any(row[3] == "2024-02-30" for row in rows)
            assert any(row[4] == "unknown" for row in rows)
            assert any(row[4] == "-12" for row in rows)
        else:
            assert any(row[2] == "not-a-date" for row in rows)
            assert any(row[3] == "free" for row in rows)
            assert any(row[3] == "-49.99" for row in rows)
