"""Expanding-window, one-year evaluation of a single prepared count history."""

import numpy as np
import pandas as pd

from src.forecasting.models import MIN_TRAIN_YEARS, predict_next_year


def _ordered_history(history: pd.DataFrame) -> pd.DataFrame:
    """Check observations, including the final year which is never used to fit."""
    if not isinstance(history, pd.DataFrame) or not history.columns.is_unique:
        raise ValueError("Expected a history DataFrame with unique column names.")
    columns = ["year", "value", "unit", "scope", "source_files"]
    missing = set(columns) - set(history.columns)
    if missing:
        raise ValueError(f"Missing evaluation columns: {sorted(missing)}.")
    if len(history) <= MIN_TRAIN_YEARS:
        raise ValueError(
            f"Evaluation needs at least {MIN_TRAIN_YEARS + 1} annual observations "
            "to reserve one observed test year."
        )

    data = history.loc[:, columns]
    if data.isna().any().any():
        raise ValueError("Missing observations or metadata in evaluation history.")
    years = data["year"]
    if not pd.api.types.is_integer_dtype(years) or (years <= 0).any():
        raise ValueError("Years must be positive integers.")
    if not years.is_unique:
        raise ValueError("Duplicate years in evaluation history.")
    data = data.sort_values("year", ignore_index=True)
    if not data["year"].diff().iloc[1:].eq(1).all():
        raise ValueError("Evaluation requires consecutive annual observations.")

    counts = data["value"]
    if (
        counts.dtype.kind not in "iuf"
        or not np.isfinite(counts).all()
        or (counts < 0).any()
        or (counts % 1 != 0).any()
    ):
        raise ValueError("Actual counts must be finite, nonnegative integers.")
    if not data["unit"].eq("count").all():
        raise ValueError("Evaluation requires count units.")
    scope = data["scope"].iloc[0]
    if not all(
        isinstance(label, str) and label.strip() and label == scope
        for label in data["scope"]
    ):
        raise ValueError("Compare counts from one healthcare scope at a time.")
    for files in data["source_files"]:
        if not isinstance(files, tuple) or not files or not all(
            isinstance(name, str) and name.strip() for name in files
        ):
            raise ValueError("Invalid source files in evaluation history.")
    return data


def _summarize(details: pd.DataFrame, test_years: tuple[int, ...]) -> pd.DataFrame:
    """Withhold both metrics when a candidate lacks any common test year."""
    records = []
    sources = set()
    for column in ("source_files", "actual_source_files"):
        for files in details[column]:
            sources.update(files)
    for model, rows in details.groupby("model", sort=False):
        valid = rows["error"].notna()
        complete = tuple(rows["forecast_year"]) == test_years and valid.all()
        records.append({
            "model": model,
            "method": "expanding_window",
            "horizon_years": 1,
            "test_years": test_years,
            "folds": len(test_years),
            "valid_folds": int(valid.sum()),
            "mae": rows["absolute_error"].mean() if complete else np.nan,
            "rmse": np.sqrt(rows["squared_error"].mean()) if complete else np.nan,
            "status": "complete" if complete else "incomplete",
            "unit": rows["unit"].iloc[0],
            "scope": rows["scope"].iloc[0],
            "source_files": tuple(sorted(sources)),
        })
    return pd.DataFrame(records)


def evaluate_models(history: pd.DataFrame) -> dict[str, pd.DataFrame]:
    """Evaluate one target, returning 'details' and 'summary' DataFrames.

    Use only years before each test year. Positive error means underprediction
    (actual minus forecast). Training sources and actual sources stay separate.
    A complete score describes test coverage, not forecast reliability.
    """
    data = _ordered_history(history)
    test_years = tuple(data["year"].iloc[MIN_TRAIN_YEARS:].tolist())
    folds = []
    for stop, year in enumerate(test_years, start=MIN_TRAIN_YEARS):
        predictions = predict_next_year(data.iloc[:stop], forecast_year=year)
        actual = data.iloc[stop]
        predictions["actual_value"] = actual["value"]
        predictions["actual_source_files"] = [
            actual["source_files"]
        ] * len(predictions)
        estimates = predictions["forecast_value"]
        valid = (
            predictions["status"].eq("ok") & np.isfinite(estimates) & estimates.ge(0)
        )
        predictions["error"] = (actual["value"] - estimates).where(valid)
        predictions["absolute_error"] = predictions["error"].abs()
        predictions["squared_error"] = predictions["error"].pow(2)
        folds.append(predictions)

    details = pd.concat(folds, ignore_index=True)
    return {"details": details, "summary": _summarize(details, test_years)}
