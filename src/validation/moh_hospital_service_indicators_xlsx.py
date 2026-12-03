"""Read-only validation of MoH 2024 health-cluster hospital service indicators.

The original worksheet contains six metrics with DIFFERENT units:
- four bed-occupancy percentages (scale 0..100, not fractions);
- monthly bed turnover (BTR / month);
- average length of stay (ALOS, days).

'MOH Indicator' is a separately published reference row, NOT a health
cluster and NOT necessarily the arithmetic mean of the cluster rows.
No values are added across indicators or averaged to reconstruct that row.
The worksheet does not contain a year; assign the year in transformation.
"""

import argparse
import hashlib
from itertools import zip_longest
from math import isfinite
from pathlib import Path

from openpyxl import load_workbook


PERCENT_COLUMNS = (
    "BOR %",
    "BOR for ICUs (NICU)",
    "BOR for ICUs (PICU)",
    "BOR for ICUs (ICU)",
)
OTHER_COLUMNS = ("BTR / month", "ALOS (days)")
INDICATOR_COLUMNS = (*PERCENT_COLUMNS, *OTHER_COLUMNS)
CLUSTER_COLUMN = "Health Clusters"
REQUIRED_COLUMNS = (*INDICATOR_COLUMNS, CLUSTER_COLUMN)
REFERENCE_LABEL = "MOH Indicator"
INDICATOR_UNITS = {
    **{name: "percent" for name in PERCENT_COLUMNS},
    "BTR / month": "turnovers_per_bed_per_month",
    "ALOS (days)": "days",
}


def validate_moh_hospital_service_indicators_xlsx(file_path: str | Path) -> dict:
    """Validate worksheet structure/values and return summary, writing nothing."""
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

        rows = sheet.iter_rows(values_only=True)
        formula_rows = formulas_sheet.iter_rows(values_only=True)
        headers = next(rows, None)
        formula_headers = next(formula_rows, None)
        if headers is None or formula_headers is None:
            raise ValueError(f"{path.name}: missing header row")
        if len(headers) != len(REQUIRED_COLUMNS) or any(
            not isinstance(name, str) or not name.strip() for name in headers
        ):
            raise ValueError(f"{path.name}: invalid column headers")
        if len(set(headers)) != len(headers):
            raise ValueError(f"{path.name}: duplicate column headers")
        missing = set(REQUIRED_COLUMNS) - set(headers)
        extra = set(headers) - set(REQUIRED_COLUMNS)
        if missing or extra:
            raise ValueError(
                f"{path.name}: missing columns {sorted(missing)}; "
                f"unexpected columns {sorted(extra)}"
            )
        col = {name: headers.index(name) for name in REQUIRED_COLUMNS}

        seen_names = set()
        clusters = []
        reference = None
        reference_row = None
        formula_cells = 0
        row_count = 0
        sentinel = object()

        for row_number, (row, formula_row) in enumerate(
            zip_longest(rows, formula_rows, fillvalue=sentinel), start=2
        ):
            if row is sentinel or formula_row is sentinel:
                raise ValueError(
                    f"{path.name}: calculated and formula worksheets have "
                    "different row counts"
                )
            row_count += 1
            label = row[col[CLUSTER_COLUMN]]
            if not isinstance(label, str) or not label.strip():
                raise ValueError(
                    f"{path.name}, row {row_number}: invalid {CLUSTER_COLUMN}"
                )
            label = label.strip()
            values = {}

            for indicator in INDICATOR_COLUMNS:
                value = row[col[indicator]]
                if type(value) not in (int, float) or not isfinite(value):
                    raise ValueError(
                        f"{path.name}, row {row_number}, {label}: "
                        f"invalid {indicator}: {value!r}"
                    )
                if indicator in PERCENT_COLUMNS and not 0 <= value <= 100:
                    raise ValueError(
                        f"{path.name}, row {row_number}, {label}: "
                        f"{indicator} percentage out of range [0, 100]: {value}"
                    )
                if indicator in OTHER_COLUMNS and value < 0:
                    raise ValueError(
                        f"{path.name}, row {row_number}, {label}: "
                        f"negative {indicator}: {value}"
                    )
                values[indicator] = value
                formula = formula_row[col[indicator]]
                if isinstance(formula, str) and formula.startswith("="):
                    formula_cells += 1

            key = label.casefold()
            if key == REFERENCE_LABEL.casefold():
                if reference is not None:
                    raise ValueError(
                        f"{path.name}, row {row_number}: duplicate {REFERENCE_LABEL!r}"
                    )
                reference = values
                reference_row = row_number
            else:
                if key in seen_names:
                    raise ValueError(
                        f"{path.name}, row {row_number}: duplicate cluster {label!r}"
                    )
                seen_names.add(key)
                clusters.append(values)

        if not clusters:
            raise ValueError(f"{path.name}: no health-cluster detail rows")
        if reference is None:
            raise ValueError(f"{path.name}: missing published {REFERENCE_LABEL!r} row")

        ranges = {
            indicator: {
                "min": min(row[indicator] for row in clusters),
                "max": max(row[indicator] for row in clusters),
            }
            for indicator in INDICATOR_COLUMNS
        }
        return {
            "health_clusters": len(clusters),
            "indicator_count": len(INDICATOR_COLUMNS),
            "numeric_data_rows": row_count,
            "moh_indicator_source_row": reference_row,
            "moh_indicator_values": reference,
            "indicator_units": dict(INDICATOR_UNITS),
            "cluster_indicator_ranges": ranges,
            "total_formula_cells": formula_cells,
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
        default=project_root / "data/raw/MoH_hospital_service_indicators_by_cluster_2024.xlsx",
    )
    args = parser.parse_args()
    for key, value in validate_moh_hospital_service_indicators_xlsx(args.source).items():
        print(f"{key}: {value}")
