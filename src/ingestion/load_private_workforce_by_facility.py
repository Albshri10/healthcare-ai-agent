import csv
import re
from pathlib import Path

from src.ingestion.db_connection import get_connection


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
FILE_PATTERN = "private_sector_workforce_by_facility_*.csv"

REQUIRED = {
    "year", "facility_type", "category", "gender",
    "nationality", "workforce_count", "unit",
    "source_file", "source_sha256",
    "reference_file", "reference_sha256",
}


def collect_private_workforce_by_facility():
    files = sorted(PROCESSED_DIR.glob(FILE_PATTERN))

    if not files:
        raise FileNotFoundError(
            f"No files matching {FILE_PATTERN}"
        )

    records = []
    seen_keys = set()

    for path in files:
        match = re.fullmatch(
            r"private_sector_workforce_by_facility_([0-9]{4})\.csv",
            path.name,
        )

        if not match:
            raise ValueError(f"Unexpected filename: {path.name}")

        file_year = int(match.group(1))
        file_count = 0

        with path.open(encoding="utf-8-sig", newline="") as file:
            reader = csv.DictReader(file)
            columns = reader.fieldnames or []

            if len(columns) != len(set(columns)):
                raise ValueError(
                    f"{path.name}: duplicate column names"
                )

            missing = REQUIRED - set(columns)

            if missing:
                raise ValueError(
                    f"{path.name}: missing columns {sorted(missing)}"
                )

            for row_number, row in enumerate(reader, start=2):
                location = f"{path.name}, row {row_number}"

                if None in row or any(
                    value is None for value in row.values()
                ):
                    raise ValueError(
                        f"{location}: malformed CSV row"
                    )

                for field in REQUIRED - {
                    "year", "workforce_count"
                }:
                    value = row[field]

                    if not value or value != value.strip():
                        raise ValueError(
                            f"{location}: invalid {field}"
                        )

                for field in (
                    "facility_type", "category",
                    "gender", "nationality"
                ):
                    if row[field].casefold() == "total":
                        raise ValueError(
                            f"{location}: Total is not valid for {field}"
                        )

                year_text = row["year"]
                count_text = row["workforce_count"]

                if (
                    not year_text
                    or not year_text.isascii()
                    or not year_text.isdigit()
                ):
                    raise ValueError(f"{location}: invalid year")

                if (
                    not count_text
                    or not count_text.isascii()
                    or not count_text.isdigit()
                ):
                    raise ValueError(
                        f"{location}: invalid workforce count"
                    )

                year = int(year_text)
                count = int(count_text)

                if year != file_year or year <= 0:
                    raise ValueError(
                        f"{location}: year does not match filename"
                    )

                if year > 2147483647 or count > 9223372036854775807:
                    raise ValueError(
                        f"{location}: integer exceeds database range"
                    )

                if row["unit"] != "count":
                    raise ValueError(f"{location}: invalid unit")

                for field in ("source_sha256", "reference_sha256"):
                    if not re.fullmatch(
                        r"[0-9a-fA-F]{64}", row[field]
                    ):
                        raise ValueError(
                            f"{location}: invalid {field}"
                        )

                key = (
                    year,
                    row["facility_type"],
                    row["category"],
                    row["gender"],
                    row["nationality"],
                )

                if key in seen_keys:
                    raise ValueError(
                        f"{location}: duplicate workforce key {key}"
                    )

                seen_keys.add(key)

                records.append((
                    *key,
                    count,
                    row["unit"],
                    row["source_file"],
                    row["source_sha256"],
                    row["reference_file"],
                    row["reference_sha256"],
                ))

                file_count += 1

        if file_count == 0:
            raise ValueError(f"{path.name}: empty dataset")

    return records


def load_private_workforce_by_facility_to_db():
    records = collect_private_workforce_by_facility()
    conn = get_connection()

    try:
        cursor = conn.cursor()

        dimensions = {
            "facility_type": (
                "dim_facility_type",
                "facility_type_name",
                "facility_type_id",
            ),
            "category": (
                "dim_workforce_category",
                "category_name",
                "category_id",
            ),
            "gender": (
                "dim_gender",
                "gender_name",
                "gender_id",
            ),
            "nationality": (
                "dim_nationality",
                "nationality_name",
                "nationality_id",
            ),
        }

        lookup = {}

        cursor.execute("SELECT year FROM core.dim_year")
        years = {row[0] for row in cursor.fetchall()}

        for name, (table, label_column, id_column) in dimensions.items():
            cursor.execute(
                f"SELECT {label_column}, {id_column} FROM core.{table}"
            )
            lookup[name] = dict(cursor.fetchall())

        for record in records:
            (
                year, facility_type, category, gender,
                nationality, count, unit, source_file,
                source_sha256, reference_file, reference_sha256,
            ) = record

            if year not in years:
                raise ValueError(
                    f"Year {year} missing from core.dim_year"
                )

            labels = {
                "facility_type": facility_type,
                "category": category,
                "gender": gender,
                "nationality": nationality,
            }

            for dimension, label in labels.items():
                if label not in lookup[dimension]:
                    raise ValueError(
                        f"{dimension} {label!r} missing from database"
                    )

            cursor.execute(
                """
                INSERT INTO core.fact_private_sector_workforce_by_facility (
                    year, facility_type_id, category_id,
                    gender_id, nationality_id, workforce_count,
                    unit, source_file, source_sha256,
                    reference_file, reference_sha256
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT ON CONSTRAINT pk_private_workforce_facility
                DO UPDATE SET
                    workforce_count = EXCLUDED.workforce_count,
                    unit = EXCLUDED.unit,
                    source_file = EXCLUDED.source_file,
                    source_sha256 = EXCLUDED.source_sha256,
                    reference_file = EXCLUDED.reference_file,
                    reference_sha256 = EXCLUDED.reference_sha256
                """,
                (
                    year,
                    lookup["facility_type"][facility_type],
                    lookup["category"][category],
                    lookup["gender"][gender],
                    lookup["nationality"][nationality],
                    count, unit, source_file, source_sha256,
                    reference_file, reference_sha256,
                ),
            )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return len(records)


if __name__ == "__main__":
    records = collect_private_workforce_by_facility()
    print("Validated records:", len(records))
    print("Total workforce:", sum(row[5] for row in records))
