import csv
import re
from pathlib import Path

from src.ingestion.db_connection import get_connection


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
FILE_PATTERN = "governmental_health_graduates_*.csv"

REQUIRED = {
    "year",
    "specialty_group",
    "institution",
    "gender",
    "nationality",
    "graduate_count",
    "unit",
    "source_file",
    "source_sha256",
}


def collect_governmental_health_graduates():
    files = sorted(PROCESSED_DIR.glob(FILE_PATTERN))

    if not files:
        raise FileNotFoundError(
            f"No processed files matching {FILE_PATTERN}"
        )

    records = []
    seen_keys = set()

    for path in files:
        match = re.fullmatch(
            r"governmental_health_graduates_([0-9]{4})[.]csv",
            path.name,
        )

        if not match:
            raise ValueError(
                f"Unexpected filename: {path.name}"
            )

        expected_year = int(match.group(1))
        file_count = 0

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
                    "year", "graduate_count"
                }:
                    value = row[field]

                    if not value or value != value.strip():
                        raise ValueError(
                            f"{location}: invalid {field}"
                        )

                for field in (
                    "specialty_group",
                    "institution",
                    "gender",
                    "nationality",
                ):
                    if row[field].casefold() == "total":
                        raise ValueError(
                            f"{location}: Total is not valid for {field}"
                        )

                year_text = row["year"]
                count_text = row["graduate_count"]

                if (
                    not year_text
                    or not year_text.isascii()
                    or not year_text.isdigit()
                ):
                    raise ValueError(
                        f"{location}: invalid year"
                    )

                if (
                    not count_text
                    or not count_text.isascii()
                    or not count_text.isdigit()
                ):
                    raise ValueError(
                        f"{location}: invalid graduate count"
                    )

                year = int(year_text)
                count = int(count_text)

                if year != expected_year or year <= 0:
                    raise ValueError(
                        f"{location}: year does not match filename"
                    )

                if (
                    year > 2147483647
                    or count > 9223372036854775807
                ):
                    raise ValueError(
                        f"{location}: integer exceeds database range"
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

                key = (
                    year,
                    row["specialty_group"],
                    row["institution"],
                    row["gender"],
                    row["nationality"],
                )

                if key in seen_keys:
                    raise ValueError(
                        f"{location}: duplicate graduate key {key}"
                    )

                seen_keys.add(key)

                records.append((
                    *key,
                    count,
                    row["unit"],
                    row["source_file"],
                    row["source_sha256"],
                ))

                file_count += 1

        if file_count == 0:
            raise ValueError(
                f"{path.name}: empty dataset"
            )

    return records


def load_governmental_health_graduates_to_db():
    records = collect_governmental_health_graduates()
    conn = get_connection()

    try:
        cursor = conn.cursor()

        cursor.execute("SELECT year FROM core.dim_year")
        years = {row[0] for row in cursor.fetchall()}

        cursor.execute("""
            SELECT classification_name, classification_id
            FROM core.dim_graduate_classification
            WHERE classification_level = 'specialty_group'
        """)
        classifications = dict(cursor.fetchall())

        cursor.execute("""
            SELECT institution_name, institution_id
            FROM core.dim_health_education_institution
            WHERE institution_sector = 'Governmental'
        """)
        institutions = dict(cursor.fetchall())

        cursor.execute("""
            SELECT gender_name, gender_id
            FROM core.dim_gender
        """)
        genders = dict(cursor.fetchall())

        cursor.execute("""
            SELECT nationality_name, nationality_id
            FROM core.dim_nationality
        """)
        nationalities = dict(cursor.fetchall())

        for record in records:
            (
                year,
                specialty_group,
                institution,
                gender,
                nationality,
                count,
                unit,
                source_file,
                source_sha256,
            ) = record

            if year not in years:
                raise ValueError(
                    f"Year {year} missing from core.dim_year"
                )

            lookups = {
                "specialty_group": (specialty_group, classifications),
                "institution": (institution, institutions),
                "gender": (gender, genders),
                "nationality": (nationality, nationalities),
            }

            for dimension, (value, mapping) in lookups.items():
                if value not in mapping:
                    raise ValueError(
                        f"{dimension} {value!r} missing from database"
                    )

            cursor.execute(
                """
                INSERT INTO core.fact_governmental_health_graduates (
                    year,
                    classification_id,
                    institution_id,
                    gender_id,
                    nationality_id,
                    graduate_count,
                    unit,
                    source_file,
                    source_sha256
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT ON CONSTRAINT
                    pk_fact_governmental_health_graduates
                DO UPDATE SET
                    graduate_count = EXCLUDED.graduate_count,
                    unit = EXCLUDED.unit,
                    source_file = EXCLUDED.source_file,
                    source_sha256 = EXCLUDED.source_sha256
                """,
                (
                    year,
                    classifications[specialty_group],
                    institutions[institution],
                    genders[gender],
                    nationalities[nationality],
                    count,
                    unit,
                    source_file,
                    source_sha256,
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
    records = collect_governmental_health_graduates()

    print("Validated records:", len(records))
    print("Total graduates:", sum(row[5] for row in records))
