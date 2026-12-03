"""Convert verified governmental health graduate counts into non-overlapping facts.

The source workbook contains section-heading rows (specialty groups), followed
by one institution per row. Four gender/nationality cells are the detail facts;
'Total' is used only for validation and is not emitted as an extra fact.
The year is supplied from separately confirmed official metadata, not guessed
from the workbook. Raw inputs are never modified.
"""

import argparse
import csv
from pathlib import Path

from openpyxl import load_workbook

from src.validation.governmental_graduates_xlsx import (
    PART_COLUMNS,
    REQUIRED_COLUMNS,
    validate_governmental_graduates_xlsx,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"

DETAIL_PARTS = {
    "Saudi Male": ("Male", "Saudi"),
    "Saudi Female": ("Female", "Saudi"),
    "Non-Saudi Male": ("Male", "Non-Saudi"),
    "Non-Saudi Female": ("Female", "Non-Saudi"),
}

FIELDS = (
    "year", "specialty_group", "institution", "gender", "nationality",
    "graduate_count", "unit", "source_file", "source_sha256",
)


def collect_governmental_graduates(source_path: str | Path, year: int) -> list[dict]:
    """Validate and return detail rows in memory without writing any files."""
    if isinstance(year, bool) or not isinstance(year, int) or not 0 < year <= 2147483647:
        raise ValueError("year must be a positive PostgreSQL INTEGER")

    source = Path(source_path)
    audit = validate_governmental_graduates_xlsx(source)
    book = load_workbook(source, read_only=True, data_only=True)
    try:
        sheet = book.active
        rows = sheet.iter_rows(values_only=True)
        headers = next(rows)
        positions = {name: headers.index(name) for name in REQUIRED_COLUMNS}
        active_group = None
        results = []
        seen = set()
        total = 0
        institutions = 0

        for line_number, row in enumerate(rows, start=2):
            # The validator has confirmed that these heading rows use all six cells.
            if all(isinstance(value, str) and value.strip() for value in row) and len(
                {value.strip() for value in row}
            ) == 1:
                active_group = row[0].strip()
                continue

            if active_group is None:
                raise ValueError(f"{source.name}, row {line_number}: missing specialty group")

            institution = row[positions["University / College"]]
            institutions += 1
            for part in PART_COLUMNS:
                gender, nationality = DETAIL_PARTS[part]
                count = row[positions[part]]
                key = (year, active_group, institution, gender, nationality)
                if key in seen:
                    raise ValueError(f"{source.name}, row {line_number}: duplicate transformed key {key}")
                seen.add(key)
                total += count
                results.append({
                    "year": year,
                    "specialty_group": active_group,
                    "institution": institution,
                    "gender": gender,
                    "nationality": nationality,
                    "graduate_count": count,
                    "unit": "count",
                    "source_file": source.name,
                    "source_sha256": audit["source_sha256"],
                })

        expected = audit["data_rows"] * len(PART_COLUMNS)
        if (institutions != audit["data_rows"] or len(results) != expected
                or len(seen) != expected or total != audit["graduates_total"]):
            raise ValueError(
                f"{source.name}: transformed counts do not match validated source "
                f"({len(results)} rows, sum {total})"
            )
        return results
    finally:
        book.close()


def write_governmental_graduates(
    source_path: str | Path, year: int, output_path: str | Path
) -> int:
    """Write an entirely new processed CSV. Never touch raw or overwrite outputs."""
    records = collect_governmental_graduates(source_path, year)
    target = Path(output_path).resolve()
    if not target.is_relative_to(PROCESSED_DIR.resolve()):
        raise ValueError(f"Output must be inside {PROCESSED_DIR}")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(records)
    return len(records)


def main() -> None:
    parser = argparse.ArgumentParser(description="Transform governmental health graduates XLSX")
    parser.add_argument("--source", type=Path, required=True, help="Original XLSX (read-only)")
    parser.add_argument("--year", type=int, required=True, help="Confirmed source reference year")
    parser.add_argument("--output", type=Path, help="New CSV under data/processed (no overwrite)")
    args = parser.parse_args()
    output = args.output or PROCESSED_DIR / f"governmental_health_graduates_{args.year}.csv"
    count = write_governmental_graduates(args.source, args.year, output)
    print(f"Wrote {count} detail records to {output}")


if __name__ == "__main__":
    main()
