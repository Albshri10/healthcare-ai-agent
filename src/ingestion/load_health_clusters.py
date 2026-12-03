import csv
import re
from pathlib import Path

from src.ingestion.db_connection import get_connection


PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

SOURCES = {
    "moh_hospital_admissions_by_gender_": (
        "gender", "admissions_count"
    ),
    "moh_hospital_admissions_by_nationality_": (
        "nationality", "admissions_count"
    ),
    "moh_hospital_discharges_by_gender_": (
        "gender", "discharges_count"
    ),
    "moh_hospital_discharges_by_nationality_": (
        "nationality", "discharges_count"
    ),
    "moh_hospital_service_indicators_by_cluster_": (
        "indicator_code", "indicator_name", "indicator_value"
    ),
}

COMMON_REQUIRED = {
    "year",
    "health_cluster",
    "source_row",
    "unit",
    "scope",
    "source_file",
    "source_sha256",
}

VALID_UNITS = {
    "count",
    "percent",
    "days",
    "turnovers_per_bed_per_month",
}


def collect_health_clusters():
    clusters = set()
    year_file_clusters = {}

    for prefix, extra_columns in SOURCES.items():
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
            required = COMMON_REQUIRED | set(extra_columns)
            file_clusters = set()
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

                    for field in required:
                        value = row[field]

                        if (
                            not value
                            or value != value.strip()
                        ):
                            raise ValueError(
                                f"{location}: invalid {field}"
                            )

                    for field in ("year", "source_row"):
                        value = row[field]

                        if (
                            not value.isascii()
                            or not value.isdigit()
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
                            f"{location}: invalid year/source row"
                        )

                    cluster = row["health_cluster"]

                    if cluster in {"Total", "MOH Indicator"}:
                        raise ValueError(
                            f"{location}: invalid health cluster"
                        )

                    if row["scope"] != "MoH health clusters":
                        raise ValueError(
                            f"{location}: unexpected scope"
                        )

                    if row["unit"] not in VALID_UNITS:
                        raise ValueError(
                            f"{location}: unsupported unit"
                        )

                    is_indicator = "service_indicators" in prefix

                    if not is_indicator and row["unit"] != "count":
                        raise ValueError(
                            f"{location}: counts must use count unit"
                        )

                    if is_indicator and row["unit"] == "count":
                        raise ValueError(
                            f"{location}: invalid indicator unit"
                        )

                    if not re.fullmatch(
                        r"[0-9a-f]{64}",
                        row["source_sha256"]
                    ):
                        raise ValueError(
                            f"{location}: invalid source hash"
                        )

                    file_clusters.add(cluster)
                    clusters.add(cluster)
                    row_count += 1

            if row_count == 0:
                raise ValueError(
                    f"{path.name}: empty dataset"
                )

            year_file_clusters.setdefault(
                expected_year, []
            ).append((path.name, file_clusters))

    for year, datasets in year_file_clusters.items():
        reference_name, reference_clusters = datasets[0]

        for filename, current_clusters in datasets[1:]:
            if current_clusters != reference_clusters:
                missing = sorted(
                    reference_clusters - current_clusters
                )
                extra = sorted(
                    current_clusters - reference_clusters
                )

                raise ValueError(
                    f"Year {year}: cluster mismatch between "
                    f"{reference_name} and {filename}. "
                    f"Missing: {missing}. Extra: {extra}"
                )

    return sorted(clusters)


def load_health_clusters_to_db():
    clusters = collect_health_clusters()
    conn = get_connection()

    try:
        cursor = conn.cursor()

        for cluster in clusters:
            cursor.execute(
                """
                INSERT INTO core.dim_health_cluster (
                    health_cluster_name
                )
                VALUES (%s)
                ON CONFLICT (health_cluster_name)
                DO NOTHING
                """,
                (cluster,)
            )

        conn.commit()

    except Exception:
        conn.rollback()
        raise

    finally:
        conn.close()

    return clusters


if __name__ == "__main__":
    clusters = collect_health_clusters()

    print("Validated health clusters:", len(clusters))
