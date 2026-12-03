"""Transform validated 2024 MoH hospital service indicators into separate facts.

The workbook has four bed-occupancy percentages (stored on a 0..100 scale),
one bed-turnover rate per month, and average length of stay in days.
Different units must NEVER be added together or treated as counts.

The 'MOH Indicator' row is a published reference, not a health cluster,
and is NOT inferred from or averaged across the 20 health clusters.

The source workbook contains no year field. Supply the source year explicitly.
Raw sources are only read; processed CSV files are never overwritten.
"""

import argparse
import csv
import hashlib
from pathlib import Path

from openpyxl import load_workbook

from src.validation.moh_hospital_service_indicators_xlsx import (
    CLUSTER_COLUMN,
    INDICATOR_COLUMNS,
    INDICATOR_UNITS,
    REFERENCE_LABEL,
    REQUIRED_COLUMNS,
    validate_moh_hospital_service_indicators_xlsx,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

# Stable codes for database/visualization, with original headers kept as labels.
INDICATOR_CODES = {
    "BOR %": "bor_overall",
    "BOR for ICUs (NICU)": "bor_nicu",
    "BOR for ICUs (PICU)": "bor_picu",
    "BOR for ICUs (ICU)": "bor_icu",
    "BTR / month": "btr_monthly",
    "ALOS (days)": "alos_days",
}

CLUSTER_FIELDS = (
    "year", "health_cluster", "source_row", "indicator_code",
    "indicator_name", "indicator_value", "unit", "scope",
    "source_file", "source_sha256",
)
REFERENCE_FIELDS = (
    "year", "reference_name", "source_row", "indicator_code",
    "indicator_name", "indicator_value", "unit", "scope",
    "source_file", "source_sha256",
)


def collect_moh_hospital_service_indicators(
    source_path: str | Path, year: int
) -> dict[str, list[dict]]:
    """Validate and return detailed and reference records in memory only."""
    if type(year) is not int or not 0 < year <= 2147483647:
        raise ValueError("year must be a positive PostgreSQL INTEGER")

    source = Path(source_path)
    audit = validate_moh_hospital_service_indicators_xlsx(source)

    cluster_records = []
    reference_records = []
    seen_clusters = set()
    seen_cluster_facts = set()
    seen_reference_facts = set()

    workbook = load_workbook(source, read_only=True, data_only=True)
    try:
        rows = workbook.active.iter_rows(values_only=True)
        headers = next(rows)
        position = {name: headers.index(name) for name in REQUIRED_COLUMNS}

        for source_row, row in enumerate(rows, start=2):
            label = row[position[CLUSTER_COLUMN]].strip()
            is_reference = label.casefold() == REFERENCE_LABEL.casefold()
            cluster_key = label.casefold()

            if not is_reference:
                if cluster_key in seen_clusters:
                    raise ValueError(f"Duplicate health cluster: {label!r}")
                seen_clusters.add(cluster_key)

            for indicator in INDICATOR_COLUMNS:
                code = INDICATOR_CODES[indicator]
                key = (year, cluster_key, code)
                seen = seen_reference_facts if is_reference else seen_cluster_facts
                if key in seen:
                    raise ValueError(f"Duplicate service-indicator fact: {key}")
                seen.add(key)

                record = {
                    "year": year,
                    "source_row": source_row,
                    "indicator_code": code,
                    "indicator_name": indicator,
                    "indicator_value": row[position[indicator]],
                    "unit": INDICATOR_UNITS[indicator],
                    "scope": (
                        "MoH published indicator"
                        if is_reference else "MoH health clusters"
                    ),
                    "source_file": source.name,
                    "source_sha256": audit["source_sha256"],
                }
                if is_reference:
                    # Explicitly not a health-cluster record.
                    reference_records.append({
                        "reference_name": REFERENCE_LABEL,
                        **record,
                    })
                else:
                    cluster_records.append({
                        "health_cluster": label,
                        **record,
                    })

        expected_clusters = audit["health_clusters"] * len(INDICATOR_COLUMNS)
        expected_reference = len(INDICATOR_COLUMNS)
        if (
            len(seen_clusters) != audit["health_clusters"]
            or len(cluster_records) != expected_clusters
            or len(reference_records) != expected_reference
            or len(seen_cluster_facts) != expected_clusters
            or len(seen_reference_facts) != expected_reference
        ):
            raise ValueError(f"{source.name}: transformed record counts do not match validation")

        reference_by_indicator = {
            row["indicator_name"]: row["indicator_value"]
            for row in reference_records
        }
        if reference_by_indicator != audit["moh_indicator_values"]:
            raise ValueError(f"{source.name}: published indicator values changed")
        if any(
            row["source_row"] != audit["moh_indicator_source_row"]
            for row in reference_records
        ):
            raise ValueError(f"{source.name}: published reference position changed")

        if hashlib.sha256(source.read_bytes()).hexdigest() != audit["source_sha256"]:
            raise ValueError(f"{source.name}: raw source changed during transformation")

        return {"clusters": cluster_records, "reference": reference_records}
    finally:
        workbook.close()


def write_moh_hospital_service_indicators(
    source_path: str | Path,
    year: int,
    clusters_output: str | Path,
    reference_output: str | Path,
) -> tuple[int, int]:
    """Create two processed CSVs, refuse overwrite and clean partial writes."""
    records = collect_moh_hospital_service_indicators(source_path, year)
    targets = [Path(clusters_output).resolve(), Path(reference_output).resolve()]
    processed_root = PROCESSED_DIR.resolve()
    if any(not target.is_relative_to(processed_root) for target in targets):
        raise ValueError(f"Both output files must be inside {processed_root}")
    if targets[0] == targets[1]:
        raise ValueError("Cluster and reference outputs must use different paths")
    for target in targets:
        if target.exists():
            raise FileExistsError(f"Refusing to overwrite existing file: {target}")

    created = []
    try:
        for target, fields, values in zip(
            targets,
            (CLUSTER_FIELDS, REFERENCE_FIELDS),
            (records["clusters"], records["reference"]),
        ):
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("x", encoding="utf-8", newline="") as stream:
                created.append(target)
                writer = csv.DictWriter(stream, fieldnames=fields)
                writer.writeheader()
                writer.writerows(values)
    except Exception:
        for target in created:
            target.unlink(missing_ok=True)
        raise

    return len(records["clusters"]), len(records["reference"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--clusters-output", type=Path)
    parser.add_argument("--reference-output", type=Path)
    args = parser.parse_args()

    clusters_output = args.clusters_output or (
        PROCESSED_DIR / f"moh_hospital_service_indicators_by_cluster_{args.year}.csv"
    )
    reference_output = args.reference_output or (
        PROCESSED_DIR / f"moh_hospital_service_indicators_moh_reference_{args.year}.csv"
    )
    n_clusters, n_reference = write_moh_hospital_service_indicators(
        args.source, args.year, clusters_output, reference_output
    )
    print(f"Wrote {n_clusters} cluster-indicator records to {Path(clusters_output).resolve()}")
    print(f"Wrote {n_reference} MOH-reference records to {Path(reference_output).resolve()}")
    print("Note: MOH Indicator is a published reference, not a cluster average or count.")


if __name__ == "__main__":
    main()
