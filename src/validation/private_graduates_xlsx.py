"""Read-only validation for private health-college graduate records.

The original workbook contains repeated institution headers and nested college
headings. Original row/block positions are preserved as provenance, not treated
as institution IDs. It does NOT assume a year from the workbook.
"""

from collections import defaultdict
import hashlib
from pathlib import Path

from openpyxl import load_workbook


REQUIRED_COLUMNS = (
    "Saudi Male",
    "Saudi Female",
    "Non-Saudi Male",
    "Non-Saudi Female",
    "Total",
    "University / College",
)
DETAIL_COLUMNS = REQUIRED_COLUMNS[:4]
MAX_BIGINT = 9223372036854775807

# An identified aggregate in the 2024 source. Match by source labels and
# verify *all* numeric components rather than trusting fixed Excel row numbers.
KNOWN_SUBTOTAL = {
    "institution": "Buraidah Private Colleges",
    "program": "College of Dentistary & Pharmacy",
    "children": ("Pharmacy", "Dentistary"),
}


def find_subtotals(records_by_block: dict, source_name: str) -> list[dict]:
    """Verify known subtotals and reject other apparent multi-row aggregates."""
    found = []
    for block_records in records_by_block.values():
        for i, parent in enumerate(block_records):
            if parent["values"][4] == 0:
                continue
            totals = [0] * 5
            children = []
            last_row = parent["source_row"]
            for child in block_records[i + 1:]:
                # A heading or a missing row interrupts the aggregate.
                if child["source_row"] != last_row + 1:
                    break
                last_row = child["source_row"]
                children.append(child)
                totals = [a + b for a, b in zip(totals, child["values"])]
                if any(a > b for a, b in zip(totals, parent["values"])):
                    break
                if len(children) >= 2 and totals == parent["values"]:
                    matches_known_rule = (
                        parent["institution"] == KNOWN_SUBTOTAL["institution"]
                        and parent["program"] == KNOWN_SUBTOTAL["program"]
                        and tuple(r["program"] for r in children) == KNOWN_SUBTOTAL["children"]
                    )
                    if not matches_known_rule:
                        raise ValueError(
                            f"{source_name}, row {parent['source_row']}: possible "
                            "unclassified subtotal; review before counting graduates"
                        )
                    found.append({
                        "institution": parent["institution"],
                        "block_row": parent["block_row"],
                        "source_row": parent["source_row"],
                        "program": parent["program"],
                        "child_rows": [r["source_row"] for r in children],
                        "total": parent["values"][4],
                    })
                    break

    # A recognizable subtotal row with changed or incomplete children must not
    # be silently treated as another 54 graduates.
    recognized_rows = {r["source_row"] for r in found}
    for block_records in records_by_block.values():
        for row in block_records:
            if (
                row["institution"] == KNOWN_SUBTOTAL["institution"]
                and row["program"] == KNOWN_SUBTOTAL["program"]
                and row["source_row"] not in recognized_rows
            ):
                raise ValueError(
                    f"{source_name}, row {row['source_row']}: expected subtotal "
                    "does not reconcile with its two detailed programs"
                )
    return found


def validate_private_graduates_xlsx(file_path: str | Path) -> dict:
    """Validate all source rows, returning a summary without changing the file."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Missing source: {path}")

    values_book = load_workbook(path, read_only=True, data_only=True)
    formula_book = None
    try:
        formula_book = load_workbook(path, read_only=True, data_only=False)
        if len(values_book.worksheets) != 1:
            raise ValueError(f"{path.name}: expected exactly one worksheet")

        sheet = values_book.active
        formula_sheet = formula_book.active
        if sheet.max_column != len(REQUIRED_COLUMNS):
            raise ValueError(
                f"{path.name}: expected {len(REQUIRED_COLUMNS)} columns; "
                f"found {sheet.max_column}"
            )

        values_rows = sheet.iter_rows(values_only=True)
        formula_rows = formula_sheet.iter_rows(values_only=True)
        headers = next(values_rows, None)
        next(formula_rows, None)
        if headers is None:
            raise ValueError(f"{path.name}: missing header row")
        if any(not isinstance(col, str) for col in headers):
            raise ValueError(f"{path.name}: invalid header names")
        if len(set(headers)) != len(headers):
            raise ValueError(f"{path.name}: duplicate column names")
        missing = set(REQUIRED_COLUMNS) - set(headers)
        unexpected = set(headers) - set(REQUIRED_COLUMNS)
        if missing or unexpected:
            raise ValueError(
                f"{path.name}: missing columns {sorted(missing)}; "
                f"unexpected columns {sorted(unexpected)}"
            )
        column = {name: i for i, name in enumerate(headers)}

        institution = None
        block_row = None
        current_heading = None
        blocks_by_institution = defaultdict(list)
        program_locations = defaultdict(list)
        seen_in_block = set()
        headings = []
        data_rows = 0
        total_graduates_raw = 0
        total_formulas = 0
        records_by_block = defaultdict(list)

        for row_number, (row, formula_row) in enumerate(
            zip(values_rows, formula_rows), start=2
        ):
            label = row[column["University / College"]]
            if (
                all(isinstance(value, str) and value.strip() for value in row)
                and len({value.strip() for value in row}) == 1
            ):
                institution = label.strip()
                block_row = row_number
                current_heading = None
                blocks_by_institution[institution].append(row_number)
                seen_in_block = set()
                continue

            if institution is None:
                raise ValueError(
                    f"{path.name}, row {row_number}: data before institution heading"
                )
            if not isinstance(label, str) or not label.strip():
                raise ValueError(f"{path.name}, row {row_number}: missing program/heading")
            program = label.strip()
            details = [row[column[name]] for name in DETAIL_COLUMNS]
            published_total = row[column["Total"]]

            # An outline heading contains no detailed counts. A cached SUM of
            # empty cells may be 0 (e.g. the source's row 23).
            if all(value is None for value in details):
                if published_total not in (None, 0):
                    raise ValueError(
                        f"{path.name}, row {row_number}: incomplete heading with "
                        f"nonzero total {published_total!r}"
                    )
                current_heading = program
                headings.append({
                    "source_row": row_number,
                    "institution": institution,
                    "heading": program,
                })
                continue

            for name, value in zip(DETAIL_COLUMNS, details):
                if type(value) is not int or not 0 <= value <= MAX_BIGINT:
                    raise ValueError(
                        f"{path.name}, row {row_number}: invalid {name}: {value!r}"
                    )
            if type(published_total) is not int or not 0 <= published_total <= MAX_BIGINT:
                raise ValueError(
                    f"{path.name}, row {row_number}: invalid Total: {published_total!r}"
                )
            if sum(details) != published_total:
                raise ValueError(
                    f"{path.name}, row {row_number}: total mismatch: "
                    f"components {sum(details)} != published {published_total}"
                )

            key = program.casefold()
            if key in seen_in_block:
                raise ValueError(
                    f"{path.name}, row {row_number}: duplicate program "
                    f"within institution block starting at row {block_row}: {program!r}"
                )
            seen_in_block.add(key)
            program_locations[(institution, program)].append({
                "block_row": block_row,
                "source_row": row_number,
                "total": published_total,
            })
            records_by_block[block_row].append({
                "institution": institution,
                "block_row": block_row,
                "source_row": row_number,
                "program": program,
                "values": details + [published_total],
            })
            total_graduates_raw += published_total
            data_rows += 1
            raw_total = formula_row[column["Total"]]
            if isinstance(raw_total, str) and raw_total.startswith("="):
                total_formulas += 1

        if data_rows == 0 or not blocks_by_institution:
            raise ValueError(f"{path.name}: no graduate records")

        subtotals = find_subtotals(records_by_block, path.name)
        subtotal_total = sum(row["total"] for row in subtotals)

        repeated_headings = {
            name: rows for name, rows in blocks_by_institution.items()
            if len(rows) > 1
        }
        repeated_programs = {
            f"{institution} | {program}": locations
            for (institution, program), locations in program_locations.items()
            if len(locations) > 1
        }
        return {
            "data_rows": data_rows,
            "institution_blocks": sum(map(len, blocks_by_institution.values())),
            "distinct_institutions": len(blocks_by_institution),
            "subheading_rows": len(headings),
            # Use this net amount for analytics; the raw amount includes
            # verified subtotal rows and would double-count graduates.
            "graduates_total": total_graduates_raw - subtotal_total,
            "graduates_total_including_subtotals": total_graduates_raw,
            "detail_data_rows": data_rows - len(subtotals),
            "subtotal_rows": subtotals,
            "total_formula_cells": total_formulas,
            "repeated_institution_headings": repeated_headings,
            "repeated_programs_across_blocks": repeated_programs,
            "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    finally:
        values_book.close()
        if formula_book is not None:
            formula_book.close()


if __name__ == "__main__":
    project_root = Path(__file__).resolve().parents[2]
    source = project_root / "data" / "raw" / "Graduates_in_Private_Health_College.xlsx"
    for key, value in validate_private_graduates_xlsx(source).items():
        print(f"{key}: {value}")
