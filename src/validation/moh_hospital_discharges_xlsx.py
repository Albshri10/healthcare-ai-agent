"""Read-only validation for MoH hospital discharges by health cluster (2024 source).

IMPORTANT SOURCE-METADATA EXCEPTION:
The source's numeric column is literally named "Total Admissions", although the
verified dataset/resource identifies these measures as hospital *discharges*.
Preserve the original header when reading; interpret validated counts as
DISCHARGES in downstream data. Do not alter the raw workbook.

The gender and nationality columns are *independent breakdowns of the same
hospital discharges*. Never add the breakdowns together or add the grand-total
row to the cluster rows. The workbook does not encode its reference year.
"""

import argparse
import hashlib
from itertools import zip_longest
from pathlib import Path

from openpyxl import load_workbook


REQUIRED_COLUMNS = (
    "Male",
    "Female",
    "Undefined",
    "Saudi",
    "Non Saudi",
    "Total Admissions",  # Mislabeled in source; represents discharges.
    "Health Cluster",
)
GENDER_COLUMNS = ("Male", "Female", "Undefined")
NATIONALITY_COLUMNS = ("Saudi", "Non Saudi")
NUMERIC_COLUMNS = (*GENDER_COLUMNS, *NATIONALITY_COLUMNS, "Total Admissions")
MAX_BIGINT = 9223372036854775807


def validate_moh_hospital_discharges_xlsx(file_path: str | Path) -> dict:
    """Validate original discharge figures without modifying source or writing files."""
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
        formula_sheet = formulas_book.active
        if sheet.max_column != len(REQUIRED_COLUMNS):
            raise ValueError(
                f"{path.name}: expected {len(REQUIRED_COLUMNS)} columns; "
                f"found {sheet.max_column}"
            )

        values_rows = sheet.iter_rows(values_only=True)
        formula_rows = formula_sheet.iter_rows(values_only=True)
        headers = next(values_rows, None)
        formula_headers = next(formula_rows, None)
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
        if formula_headers is None or tuple(formula_headers) != tuple(headers):
            raise ValueError(f"{path.name}: inconsistent workbook header views")
        col = {name: headers.index(name) for name in REQUIRED_COLUMNS}

        clusters = []
        seen_clusters = set()
        grand_total = None
        grand_total_row = None
        formulas_checked = 0
        last_row = 1

        for row_number, pair in enumerate(
            zip_longest(values_rows, formula_rows, fillvalue=None), start=2
        ):
            row, formulas_row = pair
            if row is None or formulas_row is None:
                raise ValueError(f"{path.name}: workbook value/formula rows differ")
            last_row = row_number
            name = row[col["Health Cluster"]]
            if not isinstance(name, str) or not name.strip():
                raise ValueError(f"{path.name}, row {row_number}: invalid Health Cluster")
            name = name.strip()

            values = {}
            for field in NUMERIC_COLUMNS:
                count = row[col[field]]
                if type(count) is not int or not 0 <= count <= MAX_BIGINT:
                    raise ValueError(
                        f"{path.name}, row {row_number}: invalid {field}: {count!r}"
                    )
                values[field] = count
                formula = formulas_row[col[field]]
                if isinstance(formula, str) and formula.startswith("="):
                    formulas_checked += 1

            published_total = values["Total Admissions"]
            gender_total = sum(values[field] for field in GENDER_COLUMNS)
            nationality_total = sum(values[field] for field in NATIONALITY_COLUMNS)
            if gender_total != published_total:
                raise ValueError(
                    f"{path.name}, row {row_number}, {name}: gender total "
                    f"{gender_total} != source discharge total {published_total}"
                )
            if nationality_total != published_total:
                raise ValueError(
                    f"{path.name}, row {row_number}, {name}: nationality total "
                    f"{nationality_total} != source discharge total {published_total}"
                )

            if name.casefold() == "total":
                if grand_total is not None:
                    raise ValueError(f"{path.name}, row {row_number}: duplicate Total row")
                grand_total = values
                grand_total_row = row_number
            else:
                key = name.casefold()
                if key in seen_clusters:
                    raise ValueError(
                        f"{path.name}, row {row_number}: duplicate cluster {name!r}"
                    )
                seen_clusters.add(key)
                clusters.append(values)

        if not clusters:
            raise ValueError(f"{path.name}: no health-cluster detail rows")
        if grand_total is None:
            raise ValueError(f"{path.name}: missing Total row")
        if grand_total_row != last_row:
            raise ValueError(f"{path.name}: Total row must be the last row")

        for field in NUMERIC_COLUMNS:
            calculated = sum(values[field] for values in clusters)
            reported = grand_total[field]
            if calculated != reported:
                raise ValueError(
                    f"{path.name}: grand total mismatch for {field}: "
                    f"clusters sum to {calculated}, reported {reported}"
                )

        return {
            "health_clusters": len(clusters),
            "total_discharges": grand_total["Total Admissions"],
            "male": grand_total["Male"],
            "female": grand_total["Female"],
            "undefined_gender": grand_total["Undefined"],
            "saudi": grand_total["Saudi"],
            "non_saudi": grand_total["Non Saudi"],
            "grand_total_source_row": grand_total_row,
            "total_formula_cells": formulas_checked,
            "source_total_column": "Total Admissions",
            "source_total_column_note": "Source header mislabeled; verified metric is discharges",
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
        default=project_root / "data/raw/MoH_hospital_discharges_by_cluster_and_genders.xlsx",
    )
    args = parser.parse_args()
    for key, value in validate_moh_hospital_discharges_xlsx(args.source).items():
        print(f"{key}: {value}")
