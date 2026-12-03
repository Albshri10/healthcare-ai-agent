"""Transform validated MoH admissions by health cluster, without double counting.

Source breakdowns by gender and nationality describe the SAME admissions.
They are deliberately written to two separate CSVs; NEVER add both totals.
The published national Total row is validation-only, not a detail fact.
The 2024 reference year is supplied from source metadata, not inferred from XLSX.
Raw data are read-only. Existing processed files are never overwritten.
"""

import argparse
import csv
import hashlib
from pathlib import Path

from openpyxl import load_workbook

from src.validation.moh_hospital_admissions_xlsx import (
    GENDER_COLUMNS,
    NATIONALITY_COLUMNS,
    REQUIRED_COLUMNS,
    validate_moh_hospital_admissions_xlsx,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

GENDER_FIELDS = (
    "year", "health_cluster", "source_row", "gender", "admissions_count",
    "unit", "scope", "source_file", "source_sha256",
)
NATIONALITY_FIELDS = (
    "year", "health_cluster", "source_row", "nationality", "admissions_count",
    "unit", "scope", "source_file", "source_sha256",
)
NATIONALITY_LABELS = {"Saudi": "Saudi", "Non Saudi": "Non-Saudi"}
SOURCE_SCOPE = "MoH health clusters"


def collect_moh_hospital_admissions(source_path: str | Path, year: int) -> dict:
    """Return independent gender and nationality records, with validation."""
    if type(year) is not int or not 0 < year <= 2147483647:
        raise ValueError("year must be a positive PostgreSQL INTEGER")

    source = Path(source_path)
    audit = validate_moh_hospital_admissions_xlsx(source)
    workbook = load_workbook(source, read_only=True, data_only=True)
    try:
        sheet = workbook.active
        rows = sheet.iter_rows(values_only=True)
        headers = next(rows)
        position = {name: headers.index(name) for name in REQUIRED_COLUMNS}
        gender_records = []
        nationality_records = []
        gender_seen = set()
        nationality_seen = set()
        cluster_seen = set()
        cluster_totals = {}

        for row_number, row in enumerate(rows, start=2):
            name = row[position["Health Cluster"]].strip()
            if name.casefold() == "total":
                continue  # Published national sum: never emit it as another fact.

            name_key = name.casefold()
            if name_key in cluster_seen:
                raise ValueError(f"{source.name}: repeated health cluster {name!r}")
            cluster_seen.add(name_key)
            cluster_totals[name_key] = row[position["Total Admissions"]]
            common = {
                "year": year,
                "health_cluster": name,
                "source_row": row_number,
                "unit": "count",
                "scope": SOURCE_SCOPE,
                "source_file": source.name,
                "source_sha256": audit["source_sha256"],
            }

            for gender in GENDER_COLUMNS:
                key = (year, name_key, gender)
                if key in gender_seen:
                    raise ValueError(f"Duplicate gender fact: {key}")
                gender_seen.add(key)
                gender_records.append({
                    **common,
                    "gender": gender,
                    "admissions_count": row[position[gender]],
                })

            for original_label in NATIONALITY_COLUMNS:
                nationality = NATIONALITY_LABELS[original_label]
                key = (year, name_key, nationality)
                if key in nationality_seen:
                    raise ValueError(f"Duplicate nationality fact: {key}")
                nationality_seen.add(key)
                nationality_records.append({
                    **common,
                    "nationality": nationality,
                    "admissions_count": row[position[original_label]],
                })

        expected_gender = audit["health_clusters"] * len(GENDER_COLUMNS)
        expected_nationality = audit["health_clusters"] * len(NATIONALITY_COLUMNS)
        total_by_gender = sum(r["admissions_count"] for r in gender_records)
        total_by_nationality = sum(r["admissions_count"] for r in nationality_records)
        if (
            len(cluster_seen) != audit["health_clusters"]
            or len(gender_records) != expected_gender
            or len(nationality_records) != expected_nationality
            or len(gender_seen) != expected_gender
            or len(nationality_seen) != expected_nationality
            or total_by_gender != audit["total_admissions"]
            or total_by_nationality != audit["total_admissions"]
        ):
            raise ValueError(f"{source.name}: transformed totals do not match validation")

        for key, expected in cluster_totals.items():
            by_gender = sum(
                r["admissions_count"] for r in gender_records
                if r["health_cluster"].casefold() == key
            )
            by_nationality = sum(
                r["admissions_count"] for r in nationality_records
                if r["health_cluster"].casefold() == key
            )
            if by_gender != expected or by_nationality != expected:
                raise ValueError(f"{source.name}: breakdown mismatch for {key!r}")

        if hashlib.sha256(source.read_bytes()).hexdigest() != audit["source_sha256"]:
            raise ValueError(f"{source.name}: source file changed during transformation")

        return {"gender": gender_records, "nationality": nationality_records}
    finally:
        workbook.close()


def write_moh_hospital_admissions(
    source_path: str | Path,
    year: int,
    gender_output: str | Path,
    nationality_output: str | Path,
) -> tuple[int, int]:
    """Write two new files, refusing overwrite and cleaning up on errors."""
    records = collect_moh_hospital_admissions(source_path, year)
    targets = [Path(gender_output).resolve(), Path(nationality_output).resolve()]
    processed = PROCESSED_DIR.resolve()
    if any(not p.is_relative_to(processed) for p in targets):
        raise ValueError(f"Both output files must be inside {processed}")
    if targets[0] == targets[1]:
        raise ValueError("Gender and nationality outputs must use different paths")
    for path in targets:
        if path.exists():
            raise FileExistsError(f"Refusing to overwrite existing file: {path}")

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
        for path in created:
            path.unlink(missing_ok=True)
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
        PROCESSED_DIR / f"moh_hospital_admissions_by_gender_{args.year}.csv"
    )
    nationality_output = args.nationality_output or (
        PROCESSED_DIR / f"moh_hospital_admissions_by_nationality_{args.year}.csv"
    )
    gender_count, nationality_count = write_moh_hospital_admissions(
        args.source, args.year, gender_output, nationality_output
    )
    print(f"Wrote {gender_count} gender records to {gender_output.resolve()}")
    print(f"Wrote {nationality_count} nationality records to {nationality_output.resolve()}")
    print("Note: Do not add gender and nationality totals; both describe the same admissions.")


if __name__ == "__main__":
    main()
