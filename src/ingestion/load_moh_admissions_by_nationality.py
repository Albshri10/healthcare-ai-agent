import csv
import re
from pathlib import Path

from src.ingestion.db_connection import get_connection


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

FILE_PATTERN = "moh_hospital_admissions_by_nationality_*.csv"

REQUIRED = {
    "year",
    "health_cluster",
    "source_row",
    "nationality",
    "admissions_count",
    "unit",
    "scope",
    "source_file",
    "source_sha256",
}

VALID_NATIONALITIES = {"Saudi", "Non-Saudi"}


def collect_moh_admissions_by_nationality():
    files = sorted(PROCESSED_DIR.glob(FILE_PATTERN))

    if not files:
        raise FileNotFoundError(
            f"No files matching {FILE_PATTERN}"
        )

    records = []
    seen_keys = set()
    cluster_rows = {}

    for path in files:
        match = re.fullmatch(
            r"moh_hospital_admissions_by_nationality_([0-9]{4})[.]csv",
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

            for line_number, row in enumerate(
                reader, start=2
            ):
                location = f"{path.name}, row {line_number}"

                if None in row or any(
                    value is None for value in row.values()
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

                numeric_values = {}

                for field in (
                    "year",
                    "source_row",
                    "admissions_count",
                ):
                    value = row[field]

                    if not (
                        value.isascii() and value.isdigit()
                    ):
                        raise ValueError(
                            f"{location}: invalid {field}"
                        )

                    numeric_values[field] = int(value)

                year = numeric_values["year"]
                source_row = numeric_values["source_row"]
                count = numeric_values["admissions_count"]

                if (
                    year != expected_year
                    or year <= 0
                    or year > 2147483647
                    or source_row < 2
                    or source_row > 2147483647
                    or count > 9223372036854775807
                ):
                    raise ValueError(
                        f"{location}: numeric value out of range"
                    )

                cluster = row["health_cluster"]
                nationality = row["nationality"]

                if cluster in {"Total", "MOH Indicator"}:
                    raise ValueError(
                        f"{location}: invalid health cluster"
                    )

                if nationality not in VALID_NATIONALITIES:
                    raise ValueError(
                        f"{location}: invalid nationality"
                    )

                if row["unit"] != "count":
                    raise ValueError(
                        f"{location}: invalid unit"
                    )

                if row["scope"] != "MoH health clusters":
                    raise ValueError(
                        f"{location}: invalid scope"
                    )

                if not re.fullmatch(
                    r"[0-9a-f]{64}",
                    row["source_sha256"]
                ):
                    raise ValueError(
                        f"{location}: invalid source hash"
                    )

                cluster_key = (year, cluster)
                previous_row = cluster_rows.get(cluster_key)

                if (
                    previous_row is not None
                    and previous_row != source_row
                ):
                    raise ValueError(
                        f"{location}: inconsistent source_row"
                    )

                cluster_rows[cluster_key] = source_row

                key = (year, cluster, nationality)

                if key in seen_keys:
                    raise ValueError(
                        f"{location}: duplicate admission key"
                    )

                seen_keys.add(key)

                records.append((
                    year,
                    cluster,
                    nationality,
                    count,
                    source_row,
                    row["source_file"],
                    row["source_sha256"],
                    row["unit"],
                    row["scope"],
                ))

                file_count += 1

        if file_count == 0:
            raise ValueError(
                f"{path.name}: empty dataset"
            )

    return records


def load_moh_admissions_by_nationality_to_db():
    records = collect_moh_admissions_by_nationality()
    conn = get_connection()

    try:
        cursor = conn.cursor()

        cursor.execute("SELECT year FROM core.dim_year")
        years = {row[0] for row in cursor.fetchall()}

        cursor.execute("""
            SELECT health_cluster_name, health_cluster_id
            FROM core.dim_health_cluster
        """)
        clusters = dict(cursor.fetchall())

        cursor.execute("""
            SELECT nationality_name, nationality_id
            FROM core.dim_nationality
        """)
        nationalities = dict(cursor.fetchall())

        for record in records:
            (
                year,
                cluster,
                nationality,
                count,
                source_row,
                source_file,
                source_sha256,
                unit,
                scope,
            ) = record

            if year not in years:
                raise ValueError(
                    f"Year {year} missing from core.dim_year"
                )

            if cluster not in clusters:
                raise ValueError(
                    f"Cluster {cluster!r} missing from database"
                )

            if nationality not in nationalities:
                raise ValueError(
                    f"Nationality {nationality!r} "
                    "missing from database"
                )

            cursor.execute(
                """
                INSERT INTO core.fact_moh_admissions_by_nationality (
                    year,
                    health_cluster_id,
                    nationality_id,
                    admissions_count,
                    source_row,
                    source_file,
                    source_sha256,
                    unit,
                    scope
                )
                VALUES (
                    %s, %s, %s, %s, %s,
                    %s, %s, %s, %s
                )
                ON CONFLICT (
                    year, health_cluster_id, nationality_id
                )
                DO UPDATE SET
                    admissions_count = EXCLUDED.admissions_count,
                    source_row = EXCLUDED.source_row,
                    source_file = EXCLUDED.source_file,
                    source_sha256 = EXCLUDED.source_sha256,
                    unit = EXCLUDED.unit,
                    scope = EXCLUDED.scope
                """,
                (
                    year,
                    clusters[cluster],
                    nationalities[nationality],
                    count,
                    source_row,
                    source_file,
                    source_sha256,
                    unit,
                    scope,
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
    records = collect_moh_admissions_by_nationality()

    print("Validated records:", len(records))
    print("Total admissions:", sum(r[3] for r in records))
    print("Health clusters:", len({r[1] for r in records}))
