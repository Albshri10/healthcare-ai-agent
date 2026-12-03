"""Read-only structural and arithmetic validation of governmental health graduates XLSX.

The file has section-heading rows followed by one row per institution within
that section. Totals are checks, not additional graduate records.
No year is inferred from workbook cells; official reference period is tracked
separately in source metadata and supplied later to transformations.
"""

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
PART_COLUMNS = REQUIRED_COLUMNS[:4]
MAX_BIGINT = 9223372036854775807


def validate_governmental_graduates_xlsx(file_path: str | Path) -> dict:
    """Validate every row; report counts without changing the workbook."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Missing source: {path}")

    values_book = load_workbook(path, read_only=True, data_only=True)
    formulas_book = None
    try:
        formulas_book = load_workbook(path, read_only=True, data_only=False)
        if len(values_book.worksheets) != 1:
            raise ValueError(f"{path.name}: expected one worksheet; found {len(values_book.worksheets)}")

        values_sheet = values_book.active
        formulas_sheet = formulas_book.active
        if values_sheet.max_column != len(REQUIRED_COLUMNS):
            raise ValueError(
                f"{path.name}: expected {len(REQUIRED_COLUMNS)} columns; "
                f"found {values_sheet.max_column}"
            )

        values_rows = values_sheet.iter_rows(values_only=True)
        formulas_rows = formulas_sheet.iter_rows(values_only=True)
        headers = next(values_rows, None)
        next(formulas_rows, None)
        if headers is None:
            raise ValueError(f"{path.name}: missing header row")
        if len(headers) != len(set(headers)):
            raise ValueError(f"{path.name}: duplicate column names")
        missing = set(REQUIRED_COLUMNS) - set(headers)
        extra = set(headers) - set(REQUIRED_COLUMNS)
        if missing or extra:
            raise ValueError(f"{path.name}: missing columns {sorted(missing)}; unexpected columns {sorted(extra, key=str)}")
        columns = {header: i for i, header in enumerate(headers)}

        active_group = None
        seen_groups = set()
        groups = {}
        seen_keys = set()
        data_rows = 0
        graduates = 0
        formula_totals = 0

        for line, (row, formula_row) in enumerate(zip(values_rows, formulas_rows), start=2):
            # In this original source each group heading is repeated in all 6 cells.
            if (
                len(row) == len(REQUIRED_COLUMNS)
                and all(isinstance(value, str) and value.strip() for value in row)
                and len({value.strip() for value in row}) == 1
            ):
                group = row[0].strip()
                if group.casefold() in seen_groups:
                    raise ValueError(f"{path.name}, row {line}: duplicate group heading {group!r}")
                seen_groups.add(group.casefold())
                groups[group] = 0
                active_group = group
                continue

            if active_group is None:
                raise ValueError(f"{path.name}, row {line}: graduate data appears before any group heading")

            institution = row[columns["University / College"]]
            if not isinstance(institution, str) or not institution.strip():
                raise ValueError(f"{path.name}, row {line}: missing institution name")
            if institution != institution.strip():
                raise ValueError(f"{path.name}, row {line}: institution has surrounding whitespace")
            key = (active_group.casefold(), institution.casefold())
            if key in seen_keys:
                raise ValueError(f"{path.name}, row {line}: duplicate institution within group")
            seen_keys.add(key)

            counts = []
            for label in (*PART_COLUMNS, "Total"):
                value = row[columns[label]]
                if type(value) is not int or not (0 <= value <= MAX_BIGINT):
                    raise ValueError(f"{path.name}, row {line}: invalid value in {label}: {value!r}")
                counts.append(value)

            if sum(counts[:4]) != counts[4]:
                raise ValueError(
                    f"{path.name}, row {line}: total mismatch: "
                    f"components {sum(counts[:4])} != published {counts[4]}"
                )

            raw_total = formula_row[columns["Total"]]
            if isinstance(raw_total, str) and raw_total.startswith("="):
                formula_totals += 1

            groups[active_group] += 1
            graduates += counts[4]
            data_rows += 1

        if not groups or not data_rows:
            raise ValueError(f"{path.name}: no groups or graduate records found")
        empty_groups = [group for group, count in groups.items() if count == 0]
        if empty_groups:
            raise ValueError(f"{path.name}: groups without data: {empty_groups}")

        return {
            "data_rows": data_rows,
            "groups": len(groups),
            "graduates_total": graduates,
            "total_formula_cells": formula_totals,
            "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    finally:
        values_book.close()
        if formulas_book is not None:
            formulas_book.close()


if __name__ == "__main__":
    PROJECT_ROOT = Path(__file__).resolve().parents[2]
    SOURCE = PROJECT_ROOT / "data" / "raw" / "Graduates_in_Governmental_Health_College.xlsx"
    for key, value in validate_governmental_graduates_xlsx(SOURCE).items():
        print(f"{key}: {value}")
