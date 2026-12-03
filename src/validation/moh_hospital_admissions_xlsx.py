"""Read-only validation for MoH health-cluster hospital admissions.

The worksheet has two independent breakdowns of the SAME admissions:
- Male, Female, Undefined (gender)
- Saudi, Non Saudi (nationality)
Do not add these breakdowns to each other or add the grand-total row to clusters.
The source does not define a year inside the workbook; assign it separately.
"""

import hashlib
from pathlib import Path
import argparse

from openpyxl import load_workbook


REQUIRED_COLUMNS = (
    "Male",
    "Female",
    "Undefined",
    "Saudi",
    "Non Saudi",
    "Total Admissions",
    "Health Cluster",
)
GENDER_COLUMNS = ("Male", "Female", "Undefined")
NATIONALITY_COLUMNS = ("Saudi", "Non Saudi")
NUMERIC_COLUMNS = (*GENDER_COLUMNS, *NATIONALITY_COLUMNS, "Total Admissions")
MAX_BIGINT = 9223372036854775807


def validate_moh_hospital_admissions_xlsx(file_path: str | Path) -> dict:
    """Validate counts and the grand total; return metadata without writing files."""
    path = Path(file_path)
    if not path.is_file():
        raise FileNotFoundError(f"Missing source: {path}")

    values_book = load_workbook(path, read_only=True, data_only=True)
    formulas_book = None
    try:
        formulas_book = load_workbook(path, read_only=True, data_only=False)
        if len(values_book.worksheets) != 1 or len(formulas_book.worksheets) != 1:
            raise ValueError(f"{path.name}: expected exactly one worksheet")
        sheet = values_book.active
        formulas_sheet = formulas_book.active
        if sheet.max_column != len(REQUIRED_COLUMNS):
            raise ValueError(
                f"{path.name}: expected {len(REQUIRED_COLUMNS)} columns, "
                f"found {sheet.max_column}"
            )

        values_rows = sheet.iter_rows(values_only=True)
        formula_rows = formulas_sheet.iter_rows(values_only=True)
        headers = next(values_rows, None)
        next(formula_rows, None)
        if headers is None or any(not isinstance(h, str) for h in headers):
            raise ValueError(f"{path.name}: missing or invalid column headers")
        if len(set(headers)) != len(headers):
            raise ValueError(f"{path.name}: duplicate column headers")
        missing = set(REQUIRED_COLUMNS) - set(headers)
        unexpected = set(headers) - set(REQUIRED_COLUMNS)
        if missing or unexpected:
            raise ValueError(
                f"{path.name}: missing columns {sorted(missing)}; "
                f"unexpected columns {sorted(unexpected)}"
            )
        col = {name: headers.index(name) for name in REQUIRED_COLUMNS}

        clusters = []
        seen_names = set()
        grand_total = None
        grand_total_row = None
        formulas_checked = 0

        for row_num, (row, formulas_row) in enumerate(
            zip(values_rows, formula_rows), start=2
        ):
            name = row[col["Health Cluster"]]
            if not isinstance(name, str) or not name.strip():
                raise ValueError(f"{path.name}, row {row_num}: invalid Health Cluster")
            name = name.strip()
            amounts = {}
            for field in NUMERIC_COLUMNS:
                value = row[col[field]]
                if type(value) is not int or not 0 <= value <= MAX_BIGINT:
                    raise ValueError(
                        f"{path.name}, row {row_num}: invalid {field}: {value!r}"
                    )
                amounts[field] = value
                raw_value = formulas_row[col[field]]
                if isinstance(raw_value, str) and raw_value.startswith("="):
                    formulas_checked += 1

            total = amounts["Total Admissions"]
            gender_count = sum(amounts[field] for field in GENDER_COLUMNS)
            nationality_count = sum(amounts[field] for field in NATIONALITY_COLUMNS)
            if gender_count != total:
                raise ValueError(
                    f"{path.name}, row {row_num}, {name}: gender breakdown "
                    f"{gender_count} != admissions {total}"
                )
            if nationality_count != total:
                raise ValueError(
                    f"{path.name}, row {row_num}, {name}: nationality breakdown "
                    f"{nationality_count} != admissions {total}"
                )

            if name.casefold() == "total":
                if grand_total is not None:
                    raise ValueError(f"{path.name}, row {row_num}: duplicate Total row")
                grand_total = amounts
                grand_total_row = row_num
            else:
                key = name.casefold()
                if key in seen_names:
                    raise ValueError(
                        f"{path.name}, row {row_num}: duplicate cluster {name!r}"
                    )
                seen_names.add(key)
                clusters.append(amounts)

        if not clusters:
            raise ValueError(f"{path.name}: no health-cluster detail rows")
        if grand_total is None:
            raise ValueError(f"{path.name}: missing Total row")
        if grand_total_row != sheet.max_row:
            raise ValueError(f"{path.name}: Total row must be the last row")

        for field in NUMERIC_COLUMNS:
            calculated = sum(item[field] for item in clusters)
            reported = grand_total[field]
            if calculated != reported:
                raise ValueError(
                    f"{path.name}: grand total mismatch for {field}: "
                    f"clusters sum to {calculated}, reported {reported}"
                )

        return {
            "health_clusters": len(clusters),
            "total_admissions": grand_total["Total Admissions"],
            "male": grand_total["Male"],
            "female": grand_total["Female"],
            "undefined_gender": grand_total["Undefined"],
            "saudi": grand_total["Saudi"],
            "non_saudi": grand_total["Non Saudi"],
            "grand_total_source_row": grand_total_row,
            "total_formula_cells": formulas_checked,
            "source_sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
        }
    finally:
        values_book.close()
        if formulas_book is not None:
            formulas_book.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    project_root = Path(__file__).resolve().parents[2]
    parser.add_argument(
        "--source",
        type=Path,
        default=project_root / "data/raw/MoH_hospital_admissions_by_cluster_and_genders.xlsx",
    )
    args = parser.parse_args()
    for key, value in validate_moh_hospital_admissions_xlsx(args.source).items():
        print(f"{key}: {value}")
