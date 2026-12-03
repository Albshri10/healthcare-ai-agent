import csv
from pathlib import Path

from src.ingestion.db_connection import get_connection


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
FILE_PATTERN = "private_sector_workforce_by_region_*.csv"


def collect_regions():
    files = sorted(PROCESSED_DIR.glob(FILE_PATTERN))

    if not files:
        raise FileNotFoundError(
            f"No processed files matching: {FILE_PATTERN}"
        )

    regions = set()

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

            required = {
                "year",
                "region",
                "category",
                "gender",
                "nationality",
                "workforce_count",
                "unit",
            }

            missing = required - set(columns)

            if missing:
                raise ValueError(
                    f"{path.name}: missing columns: "
                    f"{sorted(missing)}"
                )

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

                region = row["region"]

                if (
                    not region
                    or region != region.strip()
                    or region.casefold() == "total"
                ):
                    raise ValueError(
                        f"{path.name}, row {row_number}: "
                        f"invalid region: {region!r}"
                    )

                try:
                    year = int(row["year"])
                    count = int(row["workforce_count"])
                except ValueError as exc:
                    raise ValueError(
                        f"{path.name}, row {row_number}: "
                        "invalid year or workforce count"
                    ) from exc

                if (
                    year <= 0
                    or count < 0
                    or row["unit"] != "count"
                ):
                    raise ValueError(
                        f"{path.name}, row {row_number}: "
                        "invalid year, count, or unit"
                    )

                regions.add(region)
                row_count += 1

            if row_count == 0:
                raise ValueError(
                    f"{path.name}: empty dataset"
                )

    return sorted(regions)


def load_regions_to_db():
    regions = collect_regions()
    conn = get_connection()

    try:
        cursor = conn.cursor()

        for region in regions:
            cursor.execute(
                """
                INSERT INTO core.dim_region (
                    region_name
                )
                VALUES (%s)
                ON CONFLICT (region_name) DO NOTHING
                """,
                (region,)
            )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return regions


if __name__ == "__main__":
    print("Validated regions:", collect_regions())
