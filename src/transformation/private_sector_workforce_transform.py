"""Transform the private-sector workforce regional CSV to non-overlapping fact rows.

Run as a module from the repository root with --source and --year.
The original CSV is read only. Each execution creates a new processed CSV;
existing outputs are never overwritten automatically.
"""

import argparse
import csv
import hashlib
from pathlib import Path

from src.validation.private_sector_workforce_csv import validate_private_sector_csv


# These are published subtotals, NOT independent workforce categories.
COMBINED_CATEGORIES = {
    "Total Physicians and Dentists": ("Physicians", "Dentists"),
    "Total Nurses and Midwives": ("Nurses", "Midwives"),
}
DETAIL_GENDERS = ("Male", "Female")
DETAIL_NATIONALITIES = {"S": "Saudi", "NS": "Non-Saudi"}
FIELDS = (
    "year", "region", "category", "gender", "nationality",
    "workforce_count", "unit", "source_file", "source_sha256",
)


def collect_private_sector_workforce(source_path: str | Path, year: int) -> list[dict]:
    """Validate the raw source and return records with no overlapping totals."""
    source = Path(source_path)
    if not isinstance(year, int) or not 0 < year <= 2147483647:
        raise ValueError("year must be a positive PostgreSQL INTEGER")

    validate_private_sector_csv(source)

    with source.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))

    header_triplets = list(zip(*rows[:3]))
    gender_column = next(i for i, h in enumerate(header_triplets)
                         if h == ("Gender", "Gender", "Gender"))
    category_column = next(i for i, h in enumerate(header_triplets)
                           if h == ("Category", "Category", "Category"))

    regions: dict[str, dict[str, int]] = {}
    for index, (kind, region, nationality) in enumerate(header_triplets):
        if kind == "Region" and region != "Total":
            regions.setdefault(region, {})[nationality] = index

    # The validator has already checked duplicate keys and all arithmetic totals.
    by_category_gender: dict[tuple[str, str], list[str]] = {}
    for row in rows[3:]:
        category = row[category_column].strip()  # Documented whitespace normalization.
        gender = row[gender_column]
        by_category_gender[(category, gender)] = row

    # Confirm that published subtotals equal their constituent categories.
    for combined, members in COMBINED_CATEGORIES.items():
        for gender in (*DETAIL_GENDERS, "Total"):
            if (combined, gender) not in by_category_gender:
                raise ValueError(f"Missing combined category: {combined}/{gender}")
            for member in members:
                if (member, gender) not in by_category_gender:
                    raise ValueError(f"Missing detail category: {member}/{gender}")
            for region, columns in regions.items():
                for nat in (*DETAIL_NATIONALITIES, "Total"):
                    col = columns[nat]
                    found = int(by_category_gender[(combined, gender)][col].replace(",", ""))
                    expected = sum(int(by_category_gender[(member, gender)][col].replace(",", ""))
                                   for member in members)
                    if found != expected:
                        raise ValueError(
                            f"Combined category mismatch: {combined}/{gender}/{region}/{nat}: "
                            f"{found} != {expected}"
                        )

    all_categories = {category for category, _ in by_category_gender}
    unexpected_totals = {name for name in all_categories
                         if name.startswith("Total") and name not in COMBINED_CATEGORIES}
    if unexpected_totals:
        raise ValueError(f"Unclassified combined categories: {sorted(unexpected_totals)}")

    detailed_categories = sorted(all_categories - COMBINED_CATEGORIES.keys())
    source_sha = hashlib.sha256(source.read_bytes()).hexdigest()
    output_records: list[dict] = []
    for category in detailed_categories:
        for gender in DETAIL_GENDERS:
            row = by_category_gender[(category, gender)]
            for region, columns in regions.items():
                for short, nationality in DETAIL_NATIONALITIES.items():
                    count = int(row[columns[short]].replace(",", ""))
                    output_records.append({
                        "year": year,
                        "region": region,
                        "category": category,
                        "gender": gender,
                        "nationality": nationality,
                        "workforce_count": count,
                        "unit": "count",
                        "source_file": source.name,
                        "source_sha256": source_sha,
                    })

    if len(output_records) != len(detailed_categories) * 2 * len(regions) * 2:
        raise AssertionError("Unexpected transformed record count")
    return output_records


def write_private_sector_workforce(source_path: str | Path, year: int, output_path: str | Path) -> int:
    """Write one new processed CSV. Refuse to overwrite any existing output."""
    records = collect_private_sector_workforce(source_path, year)
    target = Path(output_path)
    if target.resolve() == Path(source_path).resolve():
        raise ValueError("Output path must differ from the raw source")
    target.parent.mkdir(parents=True, exist_ok=True)
    with target.open("x", encoding="utf-8", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(records)
    return len(records)


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate and transform a private-sector workforce CSV")
    parser.add_argument("--source", type=Path, required=True, help="Raw CSV file to read")
    parser.add_argument("--year", type=int, required=True, help="Reference year from official metadata")
    parser.add_argument("--output", type=Path, help="Destination CSV; never overwritten")
    args = parser.parse_args()
    output = args.output or Path("data/processed") / f"private_sector_workforce_by_region_{args.year}.csv"
    count = write_private_sector_workforce(args.source, args.year, output)
    print(f"Wrote {count} detail records to {output}")


if __name__ == "__main__":
    main()
