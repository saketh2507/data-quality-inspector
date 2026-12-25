"""Generate repeatable, intentionally imperfect CSV and TSV datasets."""

import argparse
import csv
import random
from pathlib import Path


def write_table(path: Path, columns: list[str], rows: list[list], delimiter: str) -> None:
    """Write a table with a header using the requested delimiter."""
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, delimiter=delimiter, lineterminator="\n")
        writer.writerow(columns)
        writer.writerows(rows)


def generate_samples(output_dir: Path, seed: int = 42) -> None:
    """Generate two datasets with fixed anomalies and seeded ordinary values."""
    rng = random.Random(seed)
    output_dir.mkdir(parents=True, exist_ok=True)
    names = ["Asha Patel", "Mateo Ruiz", "Lina Chen", "Noah Brooks", "Maya Shah"]
    cities = ["Austin", "Boston", "Seattle", "Denver"]
    customers = [
        [i, names[(i - 1) % len(names)], rng.choice(cities),
         f"2024-{rng.randint(1, 12):02d}-{rng.randint(1, 28):02d}", rng.randint(18, 80)]
        for i in range(1, 21)
    ]
    customers[1][2] = ""                 # Missing city
    customers[3][3] = "2024-02-30"      # Invalid calendar date
    customers[5][4] = "unknown"        # Mixed numeric/text column
    customers[7][4] = -12              # Invalid age
    customers.append(customers[0].copy())

    transactions = [
        [f"TX{i:04d}", rng.randint(1, 20), f"2024-06-{rng.randint(1, 28):02d}",
         round(rng.uniform(5, 250), 2), rng.choice(["card", "cash", "transfer"])]
        for i in range(1, 31)
    ]
    transactions[2][4] = ""            # Missing payment method
    transactions[4][2] = "not-a-date"  # Invalid date
    transactions[6][3] = "free"          # Mixed numeric/text column
    transactions[8][3] = -49.99       # Invalid amount
    transactions.append(transactions[0].copy())

    write_table(output_dir / "customers.csv",
                ["customer_id", "name", "city", "signup_date", "age"], customers, ",")
    write_table(output_dir / "transactions.tsv",
                ["transaction_id", "customer_id", "date", "amount", "payment_method"],
                transactions, "\t")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-dir", type=Path, default=Path("sample_data"))
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()
    generate_samples(args.output_dir, args.seed)
    print(f"Generated customers.csv and transactions.tsv in {args.output_dir}")


if __name__ == "__main__":
    main()
