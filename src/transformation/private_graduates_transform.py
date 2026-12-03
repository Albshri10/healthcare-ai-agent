"""Transform validated private health-college graduates into non-overlapping facts.

Each of the four gender/nationality counts becomes one record. Published Total
is not emitted. Verified subtotal rows are excluded to prevent double counting.
Repeated institution/program blocks are preserved using source row provenance.
The reference year comes from confirmed source metadata, not the workbook.
Raw files are read-only; output CSVs are created without overwriting.
"""

import argparse
import csv
import hashlib
from pathlib import Path

from openpyxl import load_workbook

from src.validation.private_graduates_xlsx import (
    DETAIL_COLUMNS,
    REQUIRED_COLUMNS,
    validate_private_graduates_xlsx,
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
    "year", "institution", "institution_block_row", "source_row",
    "program", "college_heading", "gender", "nationality",
    "graduate_count", "unit", "source_file", "source_sha256",
)


def collect_private_graduates(source_path: str | Path, year: int) -> list[dict]:
    """Validate and collect non-overlapping detail facts without writing files."""
    if type(year) is not int or not 0 < year <= 2147483647:
        raise ValueError("year must be a positive PostgreSQL INTEGER")

    source = Path(source_path)
    audit = validate_private_graduates_xlsx(source)
    excluded_rows = {item["source_row"] for item in audit["subtotal_rows"]}

    book = load_workbook(source, read_only=True, data_only=True)
    try:
        sheet = book.active
        source_rows = sheet.iter_rows(values_only=True)
        headers = next(source_rows)
        positions = {name: headers.index(name) for name in REQUIRED_COLUMNS}
        institution = None
        block_row = None
        college_heading = None
        result = []
        seen = set()
        counted_source_rows = 0
        skipped_subtotals = set()
        graduate_sum = 0

        for row_number, row in enumerate(source_rows, start=2):
            label = row[positions["University / College"]]

            # Institution header: same nonempty string in all six columns.
            if (
                all(isinstance(value, str) and value.strip() for value in row)
                and len({value.strip() for value in row}) == 1
            ):
                institution = label.strip()
                block_row = row_number
                college_heading = None
                continue

            if institution is None:
                raise ValueError(f"{source.name}, row {row_number}: missing institution")

            details = [row[positions[name]] for name in DETAIL_COLUMNS]
            if all(value is None for value in details):
                # Validated subheading, including cached zero in Total.
                college_heading = label.strip()
                continue

            if row_number in excluded_rows:
                skipped_subtotals.add(row_number)
                continue

            counted_source_rows += 1
            program = label.strip()
            for part, (gender, nationality) in DETAIL_PARTS.items():
                count = row[positions[part]]
                # The source row distinguishes repeated programs in the same
                # institution; block row documents their source grouping.
                key = (year, source.name, row_number, gender, nationality)
                if key in seen:
                    raise ValueError(
                        f"{source.name}, row {row_number}: duplicate transformed key {key}"
                    )
                seen.add(key)
                graduate_sum += count
                result.append({
                    "year": year,
                    "institution": institution,
                    "institution_block_row": block_row,
                    "source_row": row_number,
                    "program": program,
                    "college_heading": college_heading or "",
                    "gender": gender,
                    "nationality": nationality,
                    "graduate_count": count,
                    "unit": "count",
                    "source_file": source.name,
                    "source_sha256": audit["source_sha256"],
                })

        expected_rows = audit["detail_data_rows"] * len(DETAIL_PARTS)
        if (
            skipped_subtotals != excluded_rows
            or counted_source_rows != audit["detail_data_rows"]
            or len(result) != expected_rows
            or len(seen) != expected_rows
            or graduate_sum != audit["graduates_total"]
        ):
            raise ValueError(
                f"{source.name}: transformed details do not match validated "
                f"source ({len(result)} rows, {graduate_sum} graduates)"
            )
        if hashlib.sha256(source.read_bytes()).hexdigest() != audit["source_sha256"]:
            raise ValueError(f"{source.name}: source file changed during transformation")
        return result
    finally:
        book.close()


def write_private_graduates(
    source_path: str | Path, year: int, output_path: str | Path
) -> int:
    """Write a new processed CSV under data/processed; refuse overwrite."""
    records = collect_private_graduates(source_path, year)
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
    parser = argparse.ArgumentParser(
        description="Transform verified private health-college graduates XLSX"
    )
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--year", type=int, required=True)
    parser.add_argument("--output", type=Path, help="New CSV under data/processed")
    args = parser.parse_args()
    output = args.output or PROCESSED_DIR / f"private_health_graduates_{args.year}.csv"
    count = write_private_graduates(args.source, args.year, output)
    print(f"Wrote {count} detail records to {output}")


if __name__ == "__main__":
    main()
