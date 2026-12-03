"""Validate private-facilities workforce Excel against the regional CSV.

Read-only. The 2024 Excel has two documented, source-specific inconsistencies;
these are reported, NOT corrected. An erroneous category caption is resolved
only by cross-checking the independent CSV source, not by row number.
"""

import csv
import hashlib
import re
from pathlib import Path

from openpyxl import load_workbook

from src.validation.private_sector_workforce_csv import validate_private_sector_csv


EXPECTED_FACILITIES = {"Hospitals", "Medical Complexes", "Others"}
DETAIL_GENDERS = ("Male", "Female", "Total")
COMBINED_CATEGORIES = {
    "Total Physicians and Dentists": ("Physicians", "Dentists"),
    "Total Nurses and Midwives": ("Nurses", "Midwives"),
}
# Audited original: two entered non-Saudi subtotals differ by 2 persons.
KNOWN_2024_SHA256 = "ada67d12d60e8ad50398203eaf16c926869fd767d322978d66c3b6df0d14b4ec"
KNOWN_EXCEPTIONS = {
    ("Midwives", "Total", "Hospitals", "NS"): (1623, 1621),
    ("Midwives", "Total", "Others", "NS"): (337, 339),
}


def _as_count(value, location):
    if isinstance(value, bool) or not isinstance(value, int) or not (0 <= value <= 9223372036854775807):
        raise ValueError(f"{location}: invalid nonnegative BIGINT count: {value!r}")
    return value


def _csv_national_totals(path):
    """Read verified reference CSV totals by category and gender."""
    validate_private_sector_csv(path)
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.reader(stream))
    headings = list(zip(*rows[:3]))
    label_idx = next(i for i, h in enumerate(headings) if h == ("Category",) * 3)
    gender_idx = next(i for i, h in enumerate(headings) if h == ("Gender",) * 3)
    total_idx = {
        part: i for i, h in enumerate(headings)
        if h[0] == "Region" and h[1] == "Total" for part in [h[2]]
    }
    if set(total_idx) != {"Saudi", "Non-Saudi", "Total"}:
        raise ValueError("Reference CSV lacks complete national totals")
    totals = {}
    for row in rows[3:]:
        key = (row[label_idx].strip(), row[gender_idx])
        if key in totals:
            raise ValueError(f"Reference CSV duplicate {key}")
        totals[key] = {k: int(row[idx].replace(",", "")) for k, idx in total_idx.items()}
    return totals


def validate_private_facilities_xlsx(excel_path, reference_csv_path):
    """Return a validation summary; never write to either input file.

    Ambiguous duplicate category requires independent same-period CSV evidence.
    The two original 2024 discrepancies are explicitly reported by cell and
    are accepted only for the known SHA-256 source version.
    """
    excel_path, reference_csv_path = Path(excel_path), Path(reference_csv_path)
    if not excel_path.is_file():
        raise FileNotFoundError(f"Missing Excel source: {excel_path}")
    if not reference_csv_path.is_file():
        raise FileNotFoundError(f"Missing reference CSV: {reference_csv_path}")
    source_sha = hashlib.sha256(excel_path.read_bytes()).hexdigest()
    reference = _csv_national_totals(reference_csv_path)
    data_wb = load_workbook(excel_path, read_only=True, data_only=True)
    formula_wb = load_workbook(excel_path, read_only=True, data_only=False)
    try:
        if len(data_wb.worksheets) != 1:
            raise ValueError("Expected exactly one worksheet")
        sheet, formula_sheet = data_wb.active, formula_wb.active
        if sheet.max_row < 3 or sheet.max_column < 5:
            raise ValueError("Excel workbook lacks headers or data rows")

        headers = [
            (sheet.cell(1, col).value, sheet.cell(2, col).value)
            for col in range(1, sheet.max_column + 1)
        ]
        groups = {}
        gender_cols = []
        category_cols = []
        for col, (group, item) in enumerate(headers, start=1):
            if (group, item) == ("Gender", "Gender"):
                gender_cols.append(col)
            elif (group, item) == ("Category", "Category"):
                category_cols.append(col)
            elif group in (EXPECTED_FACILITIES | {"Total"}) and item in ("S", "NS", "Total"):
                if item in groups.setdefault(group, {}):
                    raise ValueError(f"Duplicate header {group}/{item}")
                groups[group][item] = col
            else:
                raise ValueError(f"Invalid header at column {col}: {group!r}/{item!r}")

        if len(gender_cols) != 1 or len(category_cols) != 1:
            raise ValueError("Expected one Gender and one Category column")
        if set(groups) != EXPECTED_FACILITIES | {"Total"} or any(
            set(cols) != {"S", "NS", "Total"} for cols in groups.values()
        ):
            raise ValueError("Missing or incomplete facility/national totals columns")
        if set(groups["Total"]) != {"S", "NS", "Total"}:
            raise ValueError("Incomplete national Total columns")

        # Validate EVERY Excel formula against its cached value. Supported source
        # formulas are simple sums of same-sheet cell references, e.g. =A3+B3.
        formula_count = 0
        for row_no in range(3, sheet.max_row + 1):
            for col_no in range(1, sheet.max_column + 1):
                raw = formula_sheet.cell(row_no, col_no).value
                if isinstance(raw, str) and raw.startswith("="):
                    if not re.fullmatch(r"=[A-Z]+[1-9][0-9]*(?:\+[A-Z]+[1-9][0-9]*)+", raw):
                        raise ValueError(f"Unsupported Excel formula {formula_sheet.cell(row_no, col_no).coordinate}: {raw!r}")
                    references = re.findall(r"[A-Z]+[1-9][0-9]*", raw)
                    expected = sum(_as_count(sheet[ref].value, f"Formula operand {ref}") for ref in references)
                    found = _as_count(sheet.cell(row_no, col_no).value, f"Cached formula {raw}")
                    if expected != found:
                        raise ValueError(f"Stale formula at {sheet.cell(row_no, col_no).coordinate}: {found} != {expected}")
                    formula_count += 1

        # Extract sequential gender groups, keeping duplicate labels separate.
        blocks = []
        values = {}
        if (sheet.max_row - 2) % 3 != 0:
            raise ValueError("Expected Male/Female/Total row triples")
        for first_row in range(3, sheet.max_row + 1, 3):
            raw_labels = [sheet.cell(r, category_cols[0]).value for r in range(first_row, first_row + 3)]
            if any(not isinstance(lbl, str) or not lbl.strip() for lbl in raw_labels):
                raise ValueError(f"Missing category near row {first_row}")
            categories = [label.strip() for label in raw_labels]
            genders = [sheet.cell(r, gender_cols[0]).value for r in range(first_row, first_row + 3)]
            if len(set(categories)) != 1 or genders != list(DETAIL_GENDERS):
                raise ValueError(f"Invalid category/gender block at row {first_row}")
            block = (categories[0], first_row)
            blocks.append(block)
            for offset, gender in enumerate(DETAIL_GENDERS):
                row_no = first_row + offset
                values[(block, gender)] = {
                    group: {part: _as_count(sheet.cell(row_no, col).value, f"{group}/{part} row {row_no}")
                            for part, col in columns.items()}
                    for group, columns in groups.items()
                }

        # Determine duplicate-caption meaning using the independent CSV.
        canonical = {}
        resolutions = []
        for block in blocks:
            caption, first_row = block
            matches = []
            for category in set(cat for cat, _ in reference):
                if all(reference.get((category, gender)) == {
                    "Saudi": values[(block, gender)]["Total"]["S"],
                    "Non-Saudi": values[(block, gender)]["Total"]["NS"],
                    "Total": values[(block, gender)]["Total"]["Total"],
                } for gender in DETAIL_GENDERS):
                    matches.append(category)
            if len(matches) != 1:
                raise ValueError(f"Cannot independently identify Excel group {caption!r} near row {first_row}: {matches}")
            matched = matches[0]
            if matched != caption:
                if (caption, matched) != ("Total Nurses and Midwives", "Pharmacists"):
                    raise ValueError(f"Unexpected source category mismatch: {caption!r} vs {matched!r}")
                resolutions.append(f"Rows {first_row}-{first_row+2}: {caption!r} is {matched!r} per regional CSV totals")
            if matched in canonical:
                raise ValueError(f"Duplicate resolved category: {matched}")
            canonical[matched] = block

        if set(canonical) != set(cat for cat, _ in reference):
            raise ValueError("Excel/CSV categories do not match")

        issues = []
        seen_exceptions = set()
        for category, block in canonical.items():
            for gender in DETAIL_GENDERS:
                by_group = values[(block, gender)]
                for group, v in by_group.items():
                    found = v["S"] + v["NS"]
                    if found != v["Total"]:
                        for part in ("S", "NS"):
                            key = (category, gender, group, part)
                            if key in KNOWN_EXCEPTIONS and (
                                source_sha == KNOWN_2024_SHA256
                                and (v[part], values[(block, "Female")][group][part]) == KNOWN_EXCEPTIONS[key]
                            ):
                                issues.append(f"{group}/{part}, {category}/{gender}: reported {v[part]} vs Female {values[(block, 'Female')][group][part]} (known discrepancy)")
                                seen_exceptions.add(key)
                        if (category, gender, group, "NS") not in seen_exceptions:
                            raise ValueError(f"Nationality total mismatch: {category}/{gender}/{group}: {found} != {v['Total']}")
                for part in ("S", "NS", "Total"):
                    expected = sum(by_group[group][part] for group in EXPECTED_FACILITIES)
                    found = by_group["Total"][part]
                    if expected != found:
                        raise ValueError(f"Facility sum mismatch: {category}/{gender}/{part}: {expected} != {found}")

            for group in groups:
                for part in ("S", "NS", "Total"):
                    found = values[(block, "Total")][group][part]
                    expected = sum(values[(block, gender)][group][part] for gender in ("Male", "Female"))
                    if found != expected and (category, "Total", group, part) not in seen_exceptions:
                        raise ValueError(f"Gender total mismatch: {category}/{group}/{part}: {found} != {expected}")

        # Validate combined-category values against disjoint detail categories,
        # using Male/Female details as the basis to avoid known faulty Midwives
        # subtotal inputs. Total is independently checked above.
        for category, members in COMBINED_CATEGORIES.items():
            for gender in ("Male", "Female"):
                for group in groups:
                    for part in ("S", "NS", "Total"):
                        found = values[(canonical[category], gender)][group][part]
                        expected = sum(values[(canonical[member], gender)][group][part] for member in members)
                        if found != expected:
                            raise ValueError(f"Combined subtotal mismatch: {category}/{gender}/{group}/{part}: {found} != {expected}")

        if source_sha == KNOWN_2024_SHA256 and seen_exceptions != set(KNOWN_EXCEPTIONS):
            raise ValueError("Known source discrepancies changed unexpectedly")
        return {
            "data_rows": sheet.max_row - 2,
            "facility_types": len(EXPECTED_FACILITIES),
            "categories": len(canonical),
            "formula_cells_checked": formula_count,
            "known_issues": issues,
            "caption_resolutions": resolutions,
            "excel_sha256": source_sha,
        }
    finally:
        data_wb.close()
        formula_wb.close()


if __name__ == "__main__":
    root = Path(__file__).resolve().parents[2]
    xlsx = root / "data/raw/Health_Manpower_in_Private_Health_Facilities.xlsx"
    csv_path = root / "data/raw/Health Manpower in the Private Sector.csv"
    result = validate_private_facilities_xlsx(xlsx, csv_path)
    for name, value in result.items():
        print(f"{name}: {value}")
