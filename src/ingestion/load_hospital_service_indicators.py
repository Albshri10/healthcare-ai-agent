import csv
import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

from src.ingestion.db_connection import get_connection


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

SOURCES = {
    "moh_hospital_service_indicators_by_cluster_": (
        "health_cluster",
        "MoH health clusters",
    ),
    "moh_hospital_service_indicators_moh_reference_": (
        "reference_name",
        "MoH published indicator",
    ),
}

VALID_UNITS = {
    "percent",
    "days",
    "turnovers_per_bed_per_month",
}

COMMON_REQUIRED = {
    "year",
    "source_row",
    "indicator_code",
    "indicator_name",
    "indicator_value",
    "unit",
    "scope",
    "source_file",
    "source_sha256",
}


def collect_hospital_service_indicators():
    definitions = {}
    seen_keys = set()

    for prefix, (entity_field, expected_scope) in SOURCES.items():
        files = sorted(
            PROCESSED_DIR.glob(f"{prefix}*.csv")
        )

        if not files:
            raise FileNotFoundError(
                f"No files matching {prefix}*.csv"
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
            required = COMMON_REQUIRED | {entity_field}
            row_count = 0

            with path.open(
                encoding="utf-8-sig",
                newline=""
            ) as file:
                reader = csv.DictReader(file)
                columns = reader.fieldnames or []

                if len(columns) != len(set(columns)):
                    raise ValueError(
                        f"{path.name}: duplicate columns"
                    )

                missing = required - set(columns)

                if missing:
                    raise ValueError(
                        f"{path.name}: missing {sorted(missing)}"
                    )

                for line_number, row in enumerate(
                    reader, start=2
                ):
                    location = f"{path.name}, row {line_number}"

                    if None in row or any(
                        value is None
                        for value in row.values()
                    ):
                        raise ValueError(
                            f"{location}: malformed CSV row"
                        )

                    for field in required:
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
                            f"{location}: invalid year or source row"
                        )

                    if row["scope"] != expected_scope:
                        raise ValueError(
                            f"{location}: unexpected scope"
                        )

                    unit = row["unit"]

                    if unit not in VALID_UNITS:
                        raise ValueError(
                            f"{location}: unsupported unit {unit!r}"
                        )

                    if not re.fullmatch(
                        r"[0-9a-f]{64}",
                        row["source_sha256"]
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

                    code = row["indicator_code"]
                    definition = (
                        row["indicator_name"],
                        unit,
                    )

                    previous = definitions.get(code)

                    if previous is not None and previous != definition:
                        raise ValueError(
                            f"{location}: conflicting definition "
                            f"for {code!r}"
                        )

                    definitions[code] = definition

                    key = (
                        path.name,
                        year,
                        row[entity_field],
                        code,
                    )

                    if key in seen_keys:
                        raise ValueError(
                            f"{location}: duplicate indicator key"
                        )

                    seen_keys.add(key)
                    row_count += 1

            if row_count == 0:
                raise ValueError(
                    f"{path.name}: empty dataset"
                )

    return [
        (code, name, unit)
        for code, (name, unit) in sorted(definitions.items())
    ]


def load_hospital_service_indicators_to_db():
    records = collect_hospital_service_indicators()
    conn = get_connection()

    try:
        cursor = conn.cursor()

        for code, name, unit in records:
            cursor.execute(
                """
                SELECT indicator_name, indicator_unit
                FROM core.dim_hospital_service_indicator
                WHERE indicator_code = %s
                """,
                (code,),
            )

            existing = cursor.fetchone()

            if existing is not None and tuple(existing) != (name, unit):
                raise ValueError(
                    f"Database definition conflict for {code!r}"
                )

            cursor.execute(
                """
                INSERT INTO core.dim_hospital_service_indicator (
                    indicator_code,
                    indicator_name,
                    indicator_unit
                )
                VALUES (%s, %s, %s)
                ON CONFLICT (indicator_code) DO NOTHING
                """,
                (code, name, unit),
            )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return records


if __name__ == "__main__":
    records = collect_hospital_service_indicators()

    print("Validated indicators:", len(records))

    for code, name, unit in records:
        print(f"{code}: {name} [{unit}]")
