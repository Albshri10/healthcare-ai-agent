"""Transform validated MoH hospital discharges by cluster into two fact datasets.

SOURCE EXCEPTION: the original workbook calls its total column "Total Admissions",
but the verified dataset describes DISCHARGES. Keep the raw column name while
reading; use the unambiguous ``discharges_count`` for processed facts.

Gender and nationality each describe the SAME discharges, so never combine the
breakdown totals. The source's national ``Total`` row is validation-only.
The reference year must be supplied from source metadata; it is not in the XLSX.
The original XLSX is read-only, and processed CSV files are never overwritten.
"""

import argparse
import csv
import hashlib
from pathlib import Path

from openpyxl import load_workbook

from src.validation.moh_hospital_discharges_xlsx import (
    GENDER_COLUMNS,
    NATIONALITY_COLUMNS,
    REQUIRED_COLUMNS,
    validate_moh_hospital_discharges_xlsx,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
SOURCE_SCOPE = "MoH health clusters"

GENDER_FIELDS = (
    "year", "health_cluster", "source_row", "gender", "discharges_count",
    "unit", "scope", "source_file", "source_sha256",
)
NATIONALITY_FIELDS = (
    "year", "health_cluster", "source_row", "nationality", "discharges_count",
    "unit", "scope", "source_file", "source_sha256",
)
NATIONALITY_LABELS = {"Saudi": "Saudi", "Non Saudi": "Non-Saudi"}


def collect_moh_hospital_discharges(source_path: str | Path, year: int) -> dict:
    """Return validated gender and nationality facts without creating files."""
    if type(year) is not int or not 0 < year <= 2147483647:
        raise ValueError("year must be a positive PostgreSQL INTEGER")

    source = Path(source_path)
    audit = validate_moh_hospital_discharges_xlsx(source)
    workbook = load_workbook(source, read_only=True, data_only=True)
    try:
        rows = workbook.active.iter_rows(values_only=True)
        headers = next(rows)
        position = {name: headers.index(name) for name in REQUIRED_COLUMNS}

        gender_records = []
        nationality_records = []
        gender_seen = set()
        nationality_seen = set()
        cluster_totals = {}

        for source_row, row in enumerate(rows, start=2):
            cluster = row[position["Health Cluster"]].strip()
            if cluster.casefold() == "total":
                continue  # No duplicated national aggregate in details.

            cluster_key = cluster.casefold()
            if cluster_key in cluster_totals:
                raise ValueError(f"{source.name}: duplicate cluster {cluster!r}")
            cluster_totals[cluster_key] = row[position["Total Admissions"]]

            for gender in GENDER_COLUMNS:
                key = (year, cluster_key, gender)
                if key in gender_seen:
                    raise ValueError(f"Duplicate discharge gender fact: {key}")
                gender_seen.add(key)
                gender_records.append({
                    "year": year,
                    "health_cluster": cluster,
                    "source_row": source_row,
                    "gender": gender,
                    "discharges_count": row[position[gender]],
                    "unit": "count",
                    "scope": SOURCE_SCOPE,
                    "source_file": source.name,
                    "source_sha256": audit["source_sha256"],
                })

            for original_label in NATIONALITY_COLUMNS:
                nationality = NATIONALITY_LABELS[original_label]
                key = (year, cluster_key, nationality)
                if key in nationality_seen:
                    raise ValueError(f"Duplicate discharge nationality fact: {key}")
                nationality_seen.add(key)
                nationality_records.append({
                    "year": year,
                    "health_cluster": cluster,
                    "source_row": source_row,
                    "nationality": nationality,
                    "discharges_count": row[position[original_label]],
                    "unit": "count",
                    "scope": SOURCE_SCOPE,
                    "source_file": source.name,
                    "source_sha256": audit["source_sha256"],
                })

        expected_gender = audit["health_clusters"] * len(GENDER_COLUMNS)
        expected_nationality = audit["health_clusters"] * len(NATIONALITY_COLUMNS)
        if (
            len(cluster_totals) != audit["health_clusters"]
            or len(gender_records) != expected_gender
            or len(nationality_records) != expected_nationality
            or len(gender_seen) != expected_gender
            or len(nationality_seen) != expected_nationality
            or sum(r["discharges_count"] for r in gender_records) != audit["total_discharges"]
            or sum(r["discharges_count"] for r in nationality_records) != audit["total_discharges"]
        ):
            raise ValueError(f"{source.name}: transformed counts do not match validation")

        for cluster_key, expected_total in cluster_totals.items():
            by_gender = sum(
                r["discharges_count"] for r in gender_records
                if r["health_cluster"].casefold() == cluster_key
            )
            by_nationality = sum(
                r["discharges_count"] for r in nationality_records
                if r["health_cluster"].casefold() == cluster_key
            )
            if by_gender != expected_total or by_nationality != expected_total:
                raise ValueError(
                    f"{source.name}: gender/nationality breakdown mismatch "
                    f"for cluster {cluster_key!r}"
                )

        if hashlib.sha256(source.read_bytes()).hexdigest() != audit["source_sha256"]:
            raise ValueError(f"{source.name}: raw source changed during transformation")

        return {"gender": gender_records, "nationality": nationality_records}
    finally:
        workbook.close()


def write_moh_hospital_discharges(
    source_path: str | Path,
    year: int,
    gender_output: str | Path,
    nationality_output: str | Path,
) -> tuple[int, int]:
    """Write separate CSVs; refuse overwrites and clean up partial writes."""
    records = collect_moh_hospital_discharges(source_path, year)
    targets = [Path(gender_output).resolve(), Path(nationality_output).resolve()]
    processed_root = PROCESSED_DIR.resolve()
    if any(not target.is_relative_to(processed_root) for target in targets):
        raise ValueError(f"Both output files must be inside {processed_root}")
    if targets[0] == targets[1]:
        raise ValueError("Gender and nationality outputs must use different paths")
    for target in targets:
        if target.exists():
            raise FileExistsError(f"Refusing to overwrite existing file: {target}")

    created = []
    try:
        for target, fields, values in zip(
            targets,
            (GENDER_FIELDS, NATIONALITY_FIELDS),
            (records["gender"], records["nationality"]),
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

    return len(records["gender"]), len(records["nationality"])


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--gender-output", type=Path)
    parser.add_argument("--nationality-output", type=Path)
    args = parser.parse_args()

    gender_output = args.gender_output or (
        PROCESSED_DIR / f"moh_hospital_discharges_by_gender_{args.year}.csv"
    )
    nationality_output = args.nationality_output or (
        PROCESSED_DIR / f"moh_hospital_discharges_by_nationality_{args.year}.csv"
    )
    gender_count, nationality_count = write_moh_hospital_discharges(
        args.source, args.year, gender_output, nationality_output
    )
    print(f"Wrote {gender_count} gender records to {gender_output.resolve()}")
    print(f"Wrote {nationality_count} nationality records to {nationality_output.resolve()}")
    print("Note: Each total counts the same discharges; do not add them together.")


if __name__ == "__main__":
    main()
