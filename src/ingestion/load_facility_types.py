import csv
from pathlib import Path

from src.ingestion.db_connection import get_connection


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
FILE_PATTERN = "private_sector_workforce_by_facility_*.csv"


def collect_facility_types():
    files = sorted(PROCESSED_DIR.glob(FILE_PATTERN))

    if not files:
        raise FileNotFoundError(
            f"No processed files matching: {FILE_PATTERN}"
        )

    facility_types = set()
    seen_keys = set()

    required = {
        "year",
        "facility_type",
        "category",
        "gender",
        "nationality",
        "workforce_count",
        "unit",
        "source_file",
        "source_sha256",
        "reference_file",
        "reference_sha256",
    }

    for path in files:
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

            missing = required - set(columns)

            if missing:
                raise ValueError(
                    f"{path.name}: missing columns: {sorted(missing)}"
                )

            row_count = 0

            for row_number, row in enumerate(reader, start=2):
                if None in row or any(
                    value is None for value in row.values()
                ):
                    raise ValueError(
                        f"{path.name}, row {row_number}: invalid CSV row"
                    )

                facility_type = row["facility_type"]

                if (
                    not facility_type
                    or facility_type != facility_type.strip()
                    or facility_type.casefold() == "total"
                ):
                    raise ValueError(
                        f"{path.name}, row {row_number}: "
                        f"invalid facility type: {facility_type!r}"
                    )

                try:
                    year = int(row["year"])
                    count = int(row["workforce_count"])
                except ValueError as exc:
                    raise ValueError(
                        f"{path.name}, row {row_number}: "
                        "invalid year or workforce count"
                    ) from exc

                if year <= 0 or count < 0 or row["unit"] != "count":
                    raise ValueError(
                        f"{path.name}, row {row_number}: "
                        "invalid year, count, or unit"
                    )

                for field in required - {
                    "year", "workforce_count", "unit"
                }:
                    value = row[field]
                    if not value or value != value.strip():
                        raise ValueError(
                            f"{path.name}, row {row_number}: "
                            f"invalid {field}"
                        )

                key = (
                    year,
                    facility_type,
                    row["category"],
                    row["gender"],
                    row["nationality"],
                )

                if key in seen_keys:
                    raise ValueError(
                        f"{path.name}, row {row_number}: "
                        f"duplicate workforce key: {key}"
                    )

                seen_keys.add(key)
                facility_types.add(facility_type)
                row_count += 1

            if row_count == 0:
                raise ValueError(
                    f"{path.name}: empty dataset"
                )

    return sorted(facility_types)


def load_facility_types_to_db():
    facility_types = collect_facility_types()
    conn = get_connection()

    try:
        cursor = conn.cursor()

        for facility_type in facility_types:
            cursor.execute(
                """
                INSERT INTO core.dim_facility_type (
                    facility_type_name
                )
                VALUES (%s)
                ON CONFLICT (facility_type_name) DO NOTHING
                """,
                (facility_type,)
            )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return facility_types


if __name__ == "__main__":
    print("Validated facility types:", collect_facility_types())
