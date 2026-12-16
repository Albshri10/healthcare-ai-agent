"""Prepare separate annual count histories for the two forecasting targets."""

from itertools import pairwise

import numpy as np
import pandas as pd

from src.analytics.primary_kpis import (
    calculate_inpatients_annual_kpis,
    calculate_phc_workforce_annual_kpis,
)


def _annual_history(
    annual: pd.DataFrame | None,
    target: str,
    unit_column: str,
    source_column: str,
    expected_scope: str,
) -> pd.DataFrame:
    """Select observed counts only, retaining each year's own source metadata."""
    columns = ["year", target, unit_column, "scope", source_column]
    if not isinstance(annual, pd.DataFrame) or annual.empty:
        raise ValueError(f"{target}: Expected a non-empty annual KPI table.")
    if not annual.columns.is_unique:
        raise ValueError(f"{target}: Duplicate column names.")
    missing = set(columns) - set(annual.columns)
    if missing:
        raise ValueError(f"{target}: Missing columns {sorted(missing)}.")

    history = annual.loc[:, columns].rename(columns={
        target: "value", unit_column: "unit", source_column: "source_files"
    })
    if history.isna().any().any():
        raise ValueError(f"{target}: Missing annual count, year or metadata.")

    years = history["year"]
    if not pd.api.types.is_integer_dtype(years) or (years <= 0).any():
        raise ValueError(f"{target}: Years must be positive integers.")
    if not years.is_unique:
        raise ValueError(f"{target}: Duplicate years.")
    history = history.sort_values("year", ignore_index=True)
    for previous, current in pairwise(history["year"].tolist()):
        if current != previous + 1:
            raise ValueError(
                f"{target}: Missing year(s) between {previous} and {current}."
            )

    values = history["value"]
    if (
        values.dtype.kind not in "iuf"
        or not np.isfinite(values).all()
        or (values < 0).any()
        or (values % 1 != 0).any()
    ):
        raise ValueError(f"{target}: Counts must be finite, nonnegative integers.")
    if not history["unit"].eq("count").all():
        raise ValueError(f"{target}: Expected unit 'count'.")
    if not history["scope"].eq(expected_scope).all():
        raise ValueError(f"{target}: Expected scope '{expected_scope}'.")

    # Inpatient KPIs report one file, while workforce KPIs report a tuple.
    def source_files(value: str | tuple[str, ...]) -> tuple[str, ...]:
        files = (value,) if isinstance(value, str) else value
        if not isinstance(files, tuple) or not files or not all(
            isinstance(name, str) and name.strip() for name in files
        ):
            raise ValueError(f"{target}: Invalid source file metadata.")
        return files

    history["source_files"] = history["source_files"].map(source_files)
    return history


def prepare_forecasting_data(
    primary_kpis: dict[str, pd.DataFrame],
) -> dict[str, pd.DataFrame]:
    """Reuse annual outputs from the primary KPI group without database access.

    Each history has year, value, unit, scope and source_files. Years are
    checked independently. Model-specific sample requirements apply later.
    """
    if not isinstance(primary_kpis, dict):
        raise ValueError("Expected a dictionary of primary KPI tables.")

    return {
        "total_inpatients": _annual_history(
            primary_kpis.get("inpatients_annual"),
            "total_inpatients", "inpatients_unit", "inpatients_source_file",
            "KSA hospitals - all health sectors",
        ),
        "total_workforce": _annual_history(
            primary_kpis.get("phc_workforce_annual"),
            "total_workforce", "workforce_unit", "source_files",
            "MoH primary healthcare centers",
        ),
    }


def load_forecasting_data() -> dict[str, pd.DataFrame]:
    """Load one primary snapshot and calculate only the two annual KPI tables."""
    from src.analytics.queries import load_primary_data

    datasets = load_primary_data()
    return prepare_forecasting_data({
        "inpatients_annual": calculate_inpatients_annual_kpis(datasets),
        "phc_workforce_annual": calculate_phc_workforce_annual_kpis(datasets),
    })
