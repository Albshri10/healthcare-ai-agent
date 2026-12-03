import csv
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from src.ingestion.db_connection import get_connection


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

PREFIX = "moh_hospital_service_indicators_moh_reference_"

REQUIRED = {
    "year",
    "reference_name",
    "source_row",
    "indicator_code",
    "indicator_name",
    "indicator_value",
    "unit",
    "scope",
    "source_file",
    "source_sha256",
}

VALID_UNITS = {
    "percent",
    "days",
    "turnovers_per_bed_per_month",
}


def collect_moh_service_indicators_reference():
    files = sorted(PROCESSED_DIR.glob(f"{PREFIX}*.csv"))

    if not files:
        raise FileNotFoundError(
            f"No files matching {PREFIX}*.csv"
        )

    records = []
    seen_keys = set()
    definitions = {}
    reference_rows = {}

    for path in files:
        match = re.fullmatch(
            re.escape(PREFIX) + r"([0-9]{4})[.]csv",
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
            newline="",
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

                for field in ("year", "source_row"):
                    value = row[field]

                    if not (
                        value.isascii() and value.isdigit()
                    ):
                        raise ValueError(
                            f"{location}: invalid {field}"
                        )

                year = int(row["year"])
                source_row = int(row["source_row"])

                if (
                    year != expected_year
                    or year <= 0
                    or year > 2147483647
                    or source_row < 2
                    or source_row > 2147483647
                ):
                    raise ValueError(
                        f"{location}: invalid year/source_row"
                    )

                reference = row["reference_name"]
                indicator_code = row["indicator_code"]
                indicator_name = row["indicator_name"]
                unit = row["unit"]
                scope = row["scope"]

                if unit not in VALID_UNITS:
                    raise ValueError(
                        f"{location}: unsupported unit"
                    )

                if scope != "MoH published indicator":
                    raise ValueError(
                        f"{location}: invalid scope"
                    )

                if not re.fullmatch(
                    r"[0-9a-f]{64}",
                    row["source_sha256"],
                ):
                    raise ValueError(
                        f"{location}: invalid source hash"
                    )

                try:
                    value = Decimal(row["indicator_value"])
                except InvalidOperation:
                    raise ValueError(
                        f"{location}: invalid indicator value"
                    )

                if not value.is_finite() or value < 0:
                    raise ValueError(
                        f"{location}: invalid indicator value"
                    )

                definition = (indicator_name, unit)

                previous_definition = definitions.get(
                    indicator_code
                )

                if (
                    previous_definition is not None
                    and previous_definition != definition
                ):
                    raise ValueError(
                        f"{location}: conflicting indicator definition"
                    )

                definitions[indicator_code] = definition

                reference_key = (year, reference)
                previous_row = reference_rows.get(
                    reference_key
                )

                if (
                    previous_row is not None
                    and previous_row != source_row
                ):
                    raise ValueError(
                        f"{location}: inconsistent source_row"
                    )

                reference_rows[reference_key] = source_row

                key = (year, indicator_code, reference)

                if key in seen_keys:
                    raise ValueError(
                        f"{location}: duplicate reference key"
                    )

                seen_keys.add(key)

                records.append((
                    year,
                    indicator_code,
                    reference,
                    value,
                    source_row,
                    row["source_file"],
                    row["source_sha256"],
                    scope,
                    indicator_name,
                    unit,
                ))

                file_count += 1

        if file_count == 0:
            raise ValueError(
                f"{path.name}: empty dataset"
            )

    return records


def load_moh_service_indicators_reference_to_db():
    records = collect_moh_service_indicators_reference()
    conn = get_connection()

    try:
        cursor = conn.cursor()

        cursor.execute("SELECT year FROM core.dim_year")
        years = {row[0] for row in cursor.fetchall()}

        cursor.execute("""
            SELECT
                indicator_code,
                indicator_id,
                indicator_name,
                indicator_unit
            FROM core.dim_hospital_service_indicator
        """)

        indicators = {
            code: (indicator_id, name, unit)
            for code, indicator_id, name, unit
            in cursor.fetchall()
        }

        for record in records:
            (
                year,
                code,
                reference,
                value,
                source_row,
                source_file,
                source_sha256,
                scope,
                name,
                unit,
            ) = record

            if year not in years:
                raise ValueError(
                    f"Year {year} missing from core.dim_year"
                )

            if code not in indicators:
                raise ValueError(
                    f"Indicator {code!r} missing from database"
                )

            indicator_id, db_name, db_unit = indicators[code]

            if (name, unit) != (db_name, db_unit):
                raise ValueError(
                    f"Definition mismatch for indicator {code!r}"
                )

            cursor.execute(
                """
                INSERT INTO
                    core.fact_moh_hospital_service_indicators_moh_reference
                (
                    year,
                    indicator_id,
                    reference_name,
                    indicator_value,
                    source_row,
                    source_file,
                    source_sha256,
                    scope
                )
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (
                    year, indicator_id, reference_name
                )
                DO UPDATE SET
                    indicator_value = EXCLUDED.indicator_value,
                    source_row = EXCLUDED.source_row,
                    source_file = EXCLUDED.source_file,
                    source_sha256 = EXCLUDED.source_sha256,
                    scope = EXCLUDED.scope
                """,
                (
                    year,
                    indicator_id,
                    reference,
                    value,
                    source_row,
                    source_file,
                    source_sha256,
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
    records = collect_moh_service_indicators_reference()

    print("Validated records:", len(records))
    print("Indicator codes:", len({r[1] for r in records}))
    print("Reference names:", len({r[2] for r in records}))
