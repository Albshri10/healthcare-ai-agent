"""One-year candidate forecasts for a single prepared annual count history."""

from numbers import Integral

import numpy as np
import pandas as pd
from sklearn.linear_model import LinearRegression


# A line needs two distinct years. This minimum does not establish reliability.
MIN_TRAIN_YEARS = 2
# Use the same smoothing weight in every fold, without tuning on test years.
SES_ALPHA = 0.5


def _training_window(training: pd.DataFrame, forecast_year: int) -> pd.DataFrame:
    """Require a consecutive training window strictly before the requested year."""
    if (
        isinstance(forecast_year, bool)
        or not isinstance(forecast_year, Integral)
        or forecast_year <= 0
    ):
        raise ValueError("forecast_year must be a positive integer.")
    if not isinstance(training, pd.DataFrame) or not training.columns.is_unique:
        raise ValueError("Expected a training DataFrame with unique column names.")
    columns = ["year", "value", "unit", "scope", "source_files"]
    missing = set(columns) - set(training.columns)
    if missing:
        raise ValueError(f"Missing training columns: {sorted(missing)}.")
    if len(training) < MIN_TRAIN_YEARS:
        raise ValueError(f"At least {MIN_TRAIN_YEARS} training years are required.")

    data = training.loc[:, columns]
    if data.isna().any().any():
        raise ValueError("Missing training values or metadata.")
    years = data["year"]
    if not pd.api.types.is_integer_dtype(years) or (years <= 0).any():
        raise ValueError("Training years must be positive integers.")
    if not years.is_unique:
        raise ValueError("Duplicate training years.")
    if (years >= forecast_year).any():
        raise ValueError("Training data includes the forecast year or a later year.")
    data = data.sort_values("year", ignore_index=True)
    expected = range(int(forecast_year) - len(data), int(forecast_year))
    if data["year"].tolist() != list(expected):
        raise ValueError(
            "Training years must be consecutive and end one year before the forecast."
        )

    values = data["value"]
    if (
        values.dtype.kind not in "iuf"
        or not np.isfinite(values).all()
        or (values < 0).any()
        or (values % 1 != 0).any()
    ):
        raise ValueError("Expected finite, nonnegative integer counts.")
    if not data["unit"].eq("count").all():
        raise ValueError("Only count targets are supported.")
    scope = data["scope"].iloc[0]
    if not all(
        isinstance(label, str) and label.strip() and label == scope
        for label in data["scope"]
    ):
        raise ValueError("Training data must have one non-empty healthcare scope.")
    for files in data["source_files"]:
        if not isinstance(files, tuple) or not files or not all(
            isinstance(name, str) and name.strip() for name in files
        ):
            raise ValueError("Expected a non-empty tuple of source filenames per year.")
    return data


def predict_next_year(training: pd.DataFrame, *, forecast_year: int) -> pd.DataFrame:
    """Fit all candidates on the same training rows for one target.

    Pass one history from load_forecasting_data() or its training prefix.
    Supply the year explicitly so an accidentally included test row is rejected.
    Keep estimates unrounded for error metrics. Invalid estimates are flagged
    and left missing, never replaced with an observed count or a zero.
    """
    data = _training_window(training, forecast_year)
    y = data["value"].to_numpy(dtype=float)
    # Consecutive years allow a zero-based time axis with one step per year.
    x = np.arange(len(y), dtype=float).reshape(-1, 1)
    trend = LinearRegression().fit(x, y)

    # Initialize the level from this window's first observation.
    level = y[0]
    for value in y[1:]:
        level = SES_ALPHA * value + (1 - SES_ALPHA) * level

    estimates = {
        "naive": y[-1],
        "historical_mean": y.mean(),
        "linear_regression": trend.predict([[len(y)]])[0],
        "simple_exponential_smoothing": level,
    }

    result = pd.DataFrame({
        "model": list(estimates),
        "forecast_year": int(forecast_year),
        "forecast_value": list(estimates.values()),
        "training_start_year": int(data["year"].iloc[0]),
        "training_end_year": int(data["year"].iloc[-1]),
        "training_observations": len(data),
        "unit": data["unit"].iloc[0],
        "scope": data["scope"].iloc[0],
    })
    sources = tuple(sorted({name for files in data["source_files"] for name in files}))
    result["source_files"] = [sources] * len(result)
    result["status"] = "ok"
    predictions = result["forecast_value"]
    result.loc[predictions < 0, "status"] = "negative_prediction"
    result.loc[~np.isfinite(predictions), "status"] = "non_finite_prediction"
    result.loc[result["status"] != "ok", "forecast_value"] = np.nan
    return result
