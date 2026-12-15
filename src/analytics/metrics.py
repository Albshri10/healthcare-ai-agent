"""Reusable calculation functions for healthcare KPIs."""

import pandas as pd
import numpy as np


def calculate_percentage(
    numerator: pd.Series,
    denominator: pd.Series
) -> pd.Series:
    """Calculate percentages safely using aligned numeric series."""

    if not numerator.index.equals(denominator.index):
        raise ValueError(
            "Numerator and denominator indices must match."
        )

    numerator = pd.to_numeric(
        numerator,
        errors="raise"
    ).astype(float)

    denominator = pd.to_numeric(
        denominator,
        errors="raise"
    ).astype(float)

    if np.isinf(numerator).any() or np.isinf(denominator).any():
        raise ValueError(
            "Percentage inputs must not contain infinite values."
        )

    return (
        numerator
        / denominator.replace(0, np.nan)
        * 100
    )

def calculate_yoy_growth(values: pd.Series) -> pd.Series:
    """Calculate growth between consecutive calendar years."""

    if values.empty:
        raise ValueError("Annual values must not be empty.")

    if not pd.api.types.is_integer_dtype(values.index.dtype):
        raise ValueError("Year index must contain integers.")

    if values.index.hasnans or (values.index <= 0).any():
        raise ValueError("Year index must contain valid positive years.")

    if not values.index.is_unique:
        raise ValueError("Duplicate years are not allowed.")

    values = pd.to_numeric(
        values,
        errors="raise"
    ).astype(float).sort_index()

    if np.isinf(values).any():
        raise ValueError("Annual values must not be infinite.")

    if (values < 0).any():
        raise ValueError("Annual values must not be negative.")

    previous = values.shift(1)

    consecutive_years = (
        values.index.to_series().diff().eq(1)
    )

    growth = calculate_percentage(
        values - previous,
        previous
    )

    return growth.where(consecutive_years)

def calculate_cagr(
    start_value: float,
    end_value: float,
    start_year: int,
    end_year: int
) -> float:
    """Calculate the compound annual growth rate."""

    for year in (start_year, end_year):
        if (
            isinstance(year, (bool, np.bool_))
            or not isinstance(year, (int, np.integer))
            or year <= 0
        ):
            raise ValueError(
                "Years must be positive integers."
            )

    if end_year < start_year:
        raise ValueError(
            "End year must not precede start year."
        )

    try:
        start_value = float(start_value)
        end_value = float(end_value)
    except (TypeError, ValueError) as exc:
        raise ValueError(
            "CAGR values must be numeric."
        ) from exc

    if not np.isfinite([start_value, end_value]).all():
        raise ValueError(
            "CAGR values must be finite."
        )

    if start_value < 0 or end_value < 0:
        raise ValueError(
            "CAGR values must not be negative."
        )

    periods = end_year - start_year

    if periods == 0 or start_value == 0:
        return np.nan

    return (
        (end_value / start_value) ** (1 / periods) - 1
    ) * 100

def calculate_historical_index(
    values: pd.Series,
    base_year: int | None = None
) -> pd.Series:
    """Calculate a historical index using a base value of 100."""

    if values.empty:
        raise ValueError("Historical values must not be empty.")

    if not pd.api.types.is_integer_dtype(values.index.dtype):
        raise ValueError("Year index must contain integers.")

    if values.index.hasnans or (values.index <= 0).any():
        raise ValueError(
            "Year index must contain valid positive years."
        )

    if not values.index.is_unique:
        raise ValueError("Duplicate years are not allowed.")

    values = pd.to_numeric(
        values,
        errors="raise"
    ).astype(float).sort_index()

    if np.isinf(values).any():
        raise ValueError(
            "Historical values must not be infinite."
        )

    if (values < 0).any():
        raise ValueError(
            "Historical values must not be negative."
        )

    if base_year is None:
        base_year = values.index.min()

    if (
        isinstance(base_year, (bool, np.bool_))
        or not isinstance(base_year, (int, np.integer))
        or base_year <= 0
    ):
        raise ValueError(
            "Base year must be a positive integer."
        )

    if base_year not in values.index:
        raise ValueError(
            f"Base year {base_year} is not available."
        )

    base_value = values.loc[base_year]

    denominator = pd.Series(
        base_value,
        index=values.index,
        dtype=float
    )

    return calculate_percentage(
        values,
        denominator
    )


def _calculate_concentration_shares(
    values: pd.Series
) -> pd.Series:
    """Validate counts and calculate concentration shares."""

    if values.empty:
        raise ValueError("Concentration values cannot be empty.")

    if values.map(
        lambda value: isinstance(value, (bool, np.bool_))
    ).any():
        raise ValueError("Boolean values are not allowed.")

    counts = pd.to_numeric(values, errors="raise").astype(float)

    if not np.isfinite(counts).all():
        raise ValueError("Concentration values must be finite.")

    if counts.lt(0).any():
        raise ValueError("Concentration values cannot be negative.")

    total = counts.sum()

    if not np.isfinite(total):
        raise ValueError("Invalid concentration total.")

    if total == 0:
        return counts * np.nan

    return counts / total


def calculate_concentration_ratio(
    values: pd.Series,
    top_n: int = 3
) -> float:
    """Calculate the percentage share of the largest N groups."""

    if (
        isinstance(top_n, (bool, np.bool_))
        or not isinstance(top_n, (int, np.integer))
        or top_n <= 0
    ):
        raise ValueError("top_n must be a positive integer.")

    shares = _calculate_concentration_shares(values)

    if len(shares) <= top_n or shares.isna().all():
        return float("nan")

    return float(shares.nlargest(top_n).sum() * 100)


def calculate_hhi(
    values: pd.Series
) -> float:
    """Calculate the Herfindahl-Hirschman Index on a 0-1 scale."""

    shares = _calculate_concentration_shares(values)

    if shares.isna().all():
        return float("nan")

    return float(shares.pow(2).sum())