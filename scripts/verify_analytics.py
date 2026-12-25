"""Execute the analytics SQL against temporary empty and populated databases."""

from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from dq_inspector.database import get_processing_history, initialize_database, save_processing_run


def main() -> None:
    sql_path = Path(__file__).resolve().parents[1] / "sql" / "analytics.sql"
    statements = [s.strip() for s in sql_path.read_text(encoding="utf-8").split(";") if s.strip()]
    with TemporaryDirectory() as directory:
        database = Path(directory) / "verification.sqlite3"
        initialize_database(database)

        def execute(label: str) -> list:
            print(f"\n{label}")
            results = []
            with closing(sqlite3.connect(database)) as connection:
                for statement in statements:
                    rows = connection.execute(statement).fetchall()
                    print(statement)
                    print("Rows:", rows)
                    results.append(rows)
            return results

        empty = execute("Empty database")
        assert empty == [[(0,)], [], [(None, None)], []]
        for name, original, cleaned in [("customers", 21, 20), ("transactions", 31, 30), ("customers", 21, 19)]:
            save_processing_run(
                database, dataset_name=name, source_filename=name + ".csv",
                original_rows=original, cleaned_rows=cleaned, column_count=5,
                validation_summary={"errors": 1}, cleaning_summary={"rows_removed": original - cleaned},
            )
        populated = execute("Populated database")
        assert populated[0] == [(3,)]
        assert populated[1] == [("customers", 2), ("transactions", 1)]
        assert abs(populated[2][0][0] - 73 / 3) < 1e-9
        assert populated[2][0][1] == 23
        assert [row[0] for row in populated[3]] == [r.run_id for r in get_processing_history(database)]
        print("Analytics checks passed.")


if __name__ == "__main__":
    main()
