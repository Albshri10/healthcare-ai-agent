import csv
import re
from pathlib import Path

from src.ingestion.db_connection import get_connection


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

SOURCES = {
    "governmental_health_graduates_*.csv": "Governmental",
    "private_health_graduates_*.csv": "Private",
}

REQUIRED = {
    "year",
    "institution",
    "gender",
    "nationality",
    "graduate_count",
    "unit",
    "source_file",
    "source_sha256",
}


def collect_health_education_institutions():
    institutions = set()

    for pattern, sector in SOURCES.items():
        files = sorted(PROCESSED_DIR.glob(pattern))

        if not files:
            raise FileNotFoundError(
                f"No processed files matching {pattern}"
            )

        prefix = pattern.split("*")[0]

        for path in files:
            match = re.fullmatch(
                re.escape(prefix) + r"([0-9]{4})[.]csv",
                path.name,
            )

            if not match:
                raise ValueError(
                    f"Unexpected filename: {path.name}"
                )

            expected_year = int(match.group(1))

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

                missing = REQUIRED - set(columns)

                if missing:
                    raise ValueError(
                        f"{path.name}: missing columns "
                        f"{sorted(missing)}"
                    )

                row_count = 0

                for row_number, row in enumerate(
                    reader, start=2
                ):
                    location = (
                        f"{path.name}, row {row_number}"
                    )

                    if None in row or any(
                        value is None
                        for value in row.values()
                    ):
                        raise ValueError(
                            f"{location}: malformed CSV row"
                        )

                    for field in REQUIRED:
                        value = row[field]

                        if not value or value != value.strip():
                            raise ValueError(
                                f"{location}: invalid {field}"
                            )

                    institution = row["institution"]

                    if institution.casefold() == "total":
                        raise ValueError(
                            f"{location}: invalid institution"
                        )

                    year_text = row["year"]
                    count_text = row["graduate_count"]

                    if (
                        not year_text.isascii()
                        or not year_text.isdigit()
                        or not count_text.isascii()
                        or not count_text.isdigit()
                    ):
                        raise ValueError(
                            f"{location}: invalid year or count"
                        )

                    year = int(year_text)
                    count = int(count_text)

                    if (
                        year != expected_year
                        or year <= 0
                        or count > 9223372036854775807
                    ):
                        raise ValueError(
                            f"{location}: invalid year or count"
                        )

                    if row["unit"] != "count":
                        raise ValueError(
                            f"{location}: invalid unit"
                        )

                    if not re.fullmatch(
                        r"[0-9a-f]{64}",
                        row["source_sha256"]
                    ):
                        raise ValueError(
                            f"{location}: invalid source_sha256"
                        )

                    institutions.add(
                        (institution, sector)
                    )
                    row_count += 1

                if row_count == 0:
                    raise ValueError(
                        f"{path.name}: empty dataset"
                    )

    return sorted(institutions)


def load_health_education_institutions_to_db():
    institutions = collect_health_education_institutions()
    conn = get_connection()

    try:
        cursor = conn.cursor()

        for institution, sector in institutions:
            cursor.execute(
                """
                INSERT INTO core.dim_health_education_institution (
                    institution_name,
                    institution_sector
                )
                VALUES (%s, %s)
                ON CONFLICT (
                    institution_name,
                    institution_sector
                ) DO NOTHING
                """,
                (institution, sector)
            )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return institutions


if __name__ == "__main__":
    institutions = collect_health_education_institutions()

    print("Validated institutions:", len(institutions))

    for sector in ("Governmental", "Private"):
        count = sum(
            1 for _, value in institutions
            if value == sector
        )
        print(f"{sector}: {count}")
