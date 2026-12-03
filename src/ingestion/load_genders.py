import csv
from pathlib import Path

from src.ingestion.db_connection import get_connection


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

VALID_GENDERS = {"Male", "Female", "Undefined"}


def collect_genders():
    if not PROCESSED_DIR.is_dir():
        raise FileNotFoundError(
            f"Missing directory: {PROCESSED_DIR}"
        )

    genders = set()
    files_with_gender = 0

    for path in sorted(PROCESSED_DIR.glob("*.csv")):
        with path.open(
            encoding="utf-8-sig",
            newline=""
        ) as file:
            reader = csv.DictReader(file)
            columns = reader.fieldnames or []

            if len(columns) != len(set(columns)):
                raise ValueError(
                    f"{path.name}: duplicate column names"
                )

            if "gender" not in columns:
                continue

            files_with_gender += 1
            row_count = 0

            for row_number, row in enumerate(
                reader, start=2
            ):
                if None in row or any(
                    value is None for value in row.values()
                ):
                    raise ValueError(
                        f"{path.name}, row {row_number}: "
                        "invalid CSV row"
                    )

                gender = row["gender"]

                if gender not in VALID_GENDERS:
                    raise ValueError(
                        f"{path.name}, row {row_number}: "
                        f"invalid gender: {gender!r}"
                    )

                genders.add(gender)
                row_count += 1

            if row_count == 0:
                raise ValueError(
                    f"{path.name}: empty gender dataset"
                )

    if files_with_gender == 0:
        raise ValueError(
            "No processed CSV files with a gender column"
        )

    return sorted(genders)


def load_genders_to_db():
    genders = collect_genders()
    conn = get_connection()

    try:
        cursor = conn.cursor()

        for gender in genders:
            cursor.execute(
                """
                INSERT INTO core.dim_gender (
                    gender_name
                )
                VALUES (%s)
                ON CONFLICT (gender_name) DO NOTHING
                """,
                (gender,)
            )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return genders


if __name__ == "__main__":
    print("Validated genders:", collect_genders())
