import csv
import re
from pathlib import Path

from src.ingestion.db_connection import get_connection


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

SOURCES = {
    "governmental_health_graduates_": "specialty_group",
    "private_health_graduates_": "program",
}

COMMON_REQUIRED = {
    "year",
    "institution",
    "gender",
    "nationality",
    "graduate_count",
    "unit",
    "source_file",
    "source_sha256",
}


def collect_graduate_classifications():
    classifications = set()

    for prefix, level in SOURCES.items():
        files = sorted(
            PROCESSED_DIR.glob(f"{prefix}*.csv")
        )

        if not files:
            raise FileNotFoundError(
                f"No processed files matching {prefix}*.csv"
            )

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
            required = COMMON_REQUIRED | {level}
            row_count = 0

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
                        f"{path.name}: missing columns "
                        f"{sorted(missing)}"
                    )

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

                    for field in required - {
                        "year", "graduate_count"
                    }:
                        value = row[field]

                        if (
                            not value
                            or value != value.strip()
                        ):
                            raise ValueError(
                                f"{location}: invalid {field}"
                            )

                    classification = row[level]

                    if classification.casefold() == "total":
                        raise ValueError(
                            f"{location}: Total is not a classification"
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
                            f"{location}: year or count out of range"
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

                    classifications.add(
                        (classification, level)
                    )

                    row_count += 1

            if row_count == 0:
                raise ValueError(
                    f"{path.name}: empty dataset"
                )

    return sorted(classifications)


def load_graduate_classifications_to_db():
    classifications = collect_graduate_classifications()
    conn = get_connection()

    try:
        cursor = conn.cursor()

        for name, level in classifications:
            cursor.execute(
                """
                INSERT INTO core.dim_graduate_classification (
                    classification_name,
                    classification_level
                )
                VALUES (%s, %s)
                ON CONFLICT (
                    classification_name,
                    classification_level
                ) DO NOTHING
                """,
                (name, level)
            )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return classifications


if __name__ == "__main__":
    classifications = collect_graduate_classifications()

    print("Validated classifications:", len(classifications))

    for level in ("specialty_group", "program"):
        count = sum(
            1 for _, value in classifications
            if value == level
        )

        print(f"{level}: {count}")
