"""Produce one exploratory next-year result per annual healthcare target."""

from math import isfinite
from numbers import Real

import pandas as pd

from src.forecasting.data_preparation import (
    load_forecasting_data,
    prepare_forecasting_data,
)
from src.forecasting.evaluation import evaluate_models
from src.forecasting.model_selection import select_model
from src.forecasting.models import MIN_TRAIN_YEARS, predict_next_year


def _select_from_history(history: pd.DataFrame) -> dict:
    """Leave all selection rules to select_model when a holdout is possible."""
    if len(history) > MIN_TRAIN_YEARS:
        evaluation = evaluate_models(history)
        return select_model(evaluation["summary"])

    sources = {name for files in history["source_files"] for name in files}
    return {
        "method": None,
        "horizon_years": 1,
        "test_years": (),
        "unit": history["unit"].iloc[0],
        "scope": history["scope"].iloc[0],
        "source_files": tuple(sorted(sources)),
        "status": "abstained",
        "selected_model": None,
        "mae": None,
        "rmse": None,
        "excluded_models": (),
        "use": "exploratory",
        "limitation": "No observed test year available after initial training.",
        "reason": (
            f"At least {MIN_TRAIN_YEARS + 1} annual observations are needed "
            "to evaluate a single holdout."
        ),
    }


def _forecast_target(target: str, history: pd.DataFrame) -> dict:
    """Select on historical errors before fitting on the full prepared history."""
    end_year = int(history["year"].iloc[-1])
    forecast_year = end_year + 1
    result = {
        "target": target,
        "history_start_year": int(history["year"].iloc[0]),
        "history_end_year": end_year,
        "observations": len(history),
        "forecast_year": forecast_year,
        "forecast_value": None,
        **_select_from_history(history),
    }
    if result["status"] != "selected":
        return result

    model = result["selected_model"]
    predictions = predict_next_year(history, forecast_year=forecast_year)
    matches = predictions.loc[predictions["model"].eq(model)]
    if len(matches) != 1:
        raise ValueError(f"{target}: Expected exactly one prediction for {model}.")
    row = matches.iloc[0]
    for key in ("forecast_year", "unit", "scope", "source_files"):
        if row[key] != result[key]:
            raise ValueError(f"{target}: Inconsistent {key} for {model}.")

    value = row["forecast_value"]
    if (
        row["status"] != "ok"
        or not isinstance(value, Real)
        or isinstance(value, bool)
        or not isfinite(value)
        or value < 0
    ):
        result.update(
            status="abstained",
            reason=f"{model} was selected but produced no valid next-year count.",
        )
        return result

    result.update(status="forecasted", forecast_value=float(value))
    return result


def run_forecasting(
    primary_kpis: dict[str, pd.DataFrame] | None = None,
) -> dict[str, dict]:
    """Load once, or reuse the primary KPI group without querying the database.

    Each target has its own history and horizon. Only 'forecasted' results
    carry an estimate, kept unrounded. On abstention, forecast_value is None.
    If the final estimate fails validation, the selected model and historical
    scores are retained for audit. No runner-up is substituted.
    """
    histories = (
        load_forecasting_data()
        if primary_kpis is None
        else prepare_forecasting_data(primary_kpis)
    )
    return {
        target: _forecast_target(target, history)
        for target, history in histories.items()
    }
