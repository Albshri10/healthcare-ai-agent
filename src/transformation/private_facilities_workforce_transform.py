"""Transform audited private-facilities workforce XLSX into non-overlapping facts.

Reference CSV is used ONLY to resolve the mislabeled Pharmacists caption by
matching national totals. Both inputs are validated before any transformation.
Raw inputs are never modified; output is a separate CSV, created exclusively.
"""

import argparse
import csv
import hashlib
from pathlib import Path

from openpyxl import load_workbook

from src.validation.private_facilities_workforce_xlsx import (
    COMBINED_CATEGORIES,
    DETAIL_GENDERS,
    EXPECTED_FACILITIES,
    _csv_national_totals,
    validate_private_facilities_xlsx,
)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
PROCESSED_DIR = PROJECT_ROOT / "data" / "processed"
DETAIL_NATIONALITIES = {"S": "Saudi", "NS": "Non-Saudi"}
FIELDS = (
    "year", "facility_type", "category", "gender", "nationality",
    "workforce_count", "unit", "source_file", "source_sha256",
    "reference_file", "reference_sha256",
)


def collect_private_facilities_workforce(
    excel_path: str | Path, reference_csv_path: str | Path, year: int
) -> list[dict]:
    """Return detail facts in memory, with totals and combined categories excluded."""
    if isinstance(year, bool) or not isinstance(year, int) or not 0 < year <= 2147483647:
        raise ValueError("year must be a positive PostgreSQL INTEGER")
    excel_path = Path(excel_path)
    reference_csv_path = Path(reference_csv_path)
    validate_private_facilities_xlsx(excel_path, reference_csv_path)
    reference = _csv_national_totals(reference_csv_path)

    workbook = load_workbook(excel_path, read_only=True, data_only=True)
    try:
        sheet = workbook.active
        headers = [
            (sheet.cell(1, col).value, sheet.cell(2, col).value)
            for col in range(1, sheet.max_column + 1)
        ]
        column_lookup = {pair: idx for idx, pair in enumerate(headers, start=1)}
        category_col = column_lookup[("Category", "Category")]
        gender_col = column_lookup[("Gender", "Gender")]
        facilities = sorted(EXPECTED_FACILITIES)
        source_sha = hashlib.sha256(excel_path.read_bytes()).hexdigest()
        reference_sha = hashlib.sha256(reference_csv_path.read_bytes()).hexdigest()
        results = []
        seen_keys = set()
        resolved_categories = set()

        for first_row in range(3, sheet.max_row + 1, 3):
            # Source rows are ordered Male/Female/Total; validator checks this.
            national_totals = {}
            for offset, gender in enumerate(DETAIL_GENDERS):
                r = first_row + offset
                if sheet.cell(r, gender_col).value != gender:
                    raise ValueError(f"Unexpected gender at row {r}")
                national_totals[gender] = {
                    "Saudi": sheet.cell(r, column_lookup[("Total", "S")]).value,
                    "Non-Saudi": sheet.cell(r, column_lookup[("Total", "NS")]).value,
                    "Total": sheet.cell(r, column_lookup[("Total", "Total")]).value,
                }

            matches = sorted(cat for cat in {cat for cat, _ in reference}
                             if all(reference.get((cat, gender)) == national_totals[gender]
                                    for gender in DETAIL_GENDERS))
            if len(matches) != 1:
                raise ValueError(f"Could not uniquely resolve category at row {first_row}: {matches}")
            category = matches[0]
            if category in resolved_categories:
                raise ValueError(f"Duplicate resolved category: {category}")
            resolved_categories.add(category)
            if category in COMBINED_CATEGORIES:
                continue  # Published subtotal, not a new workforce population.

            for offset, gender in enumerate(("Male", "Female")):
                row_number = first_row + offset
                for facility in facilities:
                    for code, nationality in DETAIL_NATIONALITIES.items():
                        count = sheet.cell(row_number, column_lookup[(facility, code)]).value
                        key = (year, facility, category, gender, nationality)
                        if key in seen_keys:
                            raise ValueError(f"Duplicate detail key: {key}")
                        seen_keys.add(key)
                        results.append({
                            "year": year,
                            "facility_type": facility,
                            "category": category,
                            "gender": gender,
                            "nationality": nationality,
                            "workforce_count": count,
                            "unit": "count",
                            "source_file": excel_path.name,
                            "source_sha256": source_sha,
                            "reference_file": reference_csv_path.name,
                            "reference_sha256": reference_sha,
                        })
    finally:
        workbook.close()

    atomic_categories = resolved_categories - set(COMBINED_CATEGORIES)
    expected_length = len(atomic_categories) * 2 * len(EXPECTED_FACILITIES) * 2
    if len(results) != expected_length or not results:
        raise ValueError(f"Unexpected transformed record count: {len(results)} != {expected_length}")
    return results


def write_private_facilities_workforce(
    excel_path: str | Path, reference_csv_path: str | Path, year: int,
    output_path: str | Path
) -> int:
    """Write validated data to a new processed CSV, never overwriting a file."""
    records = collect_private_facilities_workforce(excel_path, reference_csv_path, year)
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
    parser = argparse.ArgumentParser(description="Transform verified private facilities XLSX")
    parser.add_argument("--source", type=Path, required=True, help="Raw private facilities XLSX")
    parser.add_argument("--reference", type=Path, required=True, help="Verified regional CSV reference")
    parser.add_argument("--year", type=int, required=True, help="Year documented in official metadata")
    parser.add_argument("--output", type=Path, help="New processed CSV (never overwritten)")
    args = parser.parse_args()
    output = args.output or PROCESSED_DIR / f"private_sector_workforce_by_facility_{args.year}.csv"
    count = write_private_facilities_workforce(args.source, args.reference, args.year, output)
    print(f"Wrote {count} detail records to {output}")


if __name__ == "__main__":
    main()
