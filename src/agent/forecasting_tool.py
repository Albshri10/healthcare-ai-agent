"""Validate one annual forecast and compare it with its observed baseline.

For several targets, run the engine once and pass the same forecasts mapping
to get_forecast for each request. Use a single primary KPI snapshot whenever
a question needs both observed and estimated values.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from math import isfinite
from typing import Literal

import pandas as pd

from src.agent.analytics_tool import get_actual
from src.agent.contracts import AnnualEvidence, AnnualRequest, AnnualResult
from src.analytics.metrics import calculate_percentage
from src.forecasting.forecasting_engine import run_forecasting


@dataclass(frozen=True, slots=True, kw_only=True)
class ForecastComparison:
    """Signed changes relative to the observed count, kept at full precision."""

    status: Literal["compared", "unavailable", "abstained", "error"]
    actual: AnnualResult
    forecast: AnnualResult
    difference: int | float | None = None
    difference_pct: float | None = None
    reason: str | None = None


def _outside_horizon(request: AnnualRequest, last: int) -> AnnualResult:
    return AnnualResult(
        request=request, status="unavailable", history_end_year=last,
        reason=(
            f"Only {last + 1} is within the one-year forecast horizon for "
            f"{request.target}. The requested year is {request.year}."
        ),
    )


def _read_result(
    request: AnnualRequest,
    forecasts: Mapping[str, dict],
    expected_last: int | None,
) -> AnnualResult:
    """Check the engine's evidence independently of the requested year."""
    row = forecasts[request.target]
    if row["status"] not in ("forecasted", "abstained"):
        raise ValueError("Unexpected engine status.")

    evidence = AnnualEvidence(
        target=row["target"], year=row["forecast_year"],
        scope=row["scope"], unit=row["unit"], source_files=row["source_files"],
    )
    last = row["history_end_year"]
    if (
        evidence.target != request.target
        or type(last) is not int or last < 1
        or type(row["horizon_years"]) is not int or row["horizon_years"] != 1
        or evidence.year != last + 1
        or (expected_last is not None and last != expected_last)
    ):
        raise ValueError("Inconsistent forecast target or horizon.")
    if request.year != evidence.year:
        return _outside_horizon(request, last)

    # AnnualResult also rejects abstentions with a value and invalid estimates.
    return AnnualResult(
        request=request, status=row["status"], evidence=evidence,
        value=row["forecast_value"], history_end_year=last,
        selected_model=row["selected_model"], reason=row.get("reason"),
        use=row["use"], limitation=row["limitation"],
    )


def get_forecast(
    request: AnnualRequest, *,
    primary_kpis: dict[str, pd.DataFrame] | None = None,
    forecasts: Mapping[str, dict] | None = None,
) -> AnnualResult:
    """Use an existing engine result, a primary snapshot, or a standalone run.

    Supplying forecasts never calls the engine. Supplying primary_kpis never
    reloads data. With neither argument the engine loads its own primary data.
    """
    if not isinstance(request, AnnualRequest) or request.kind != "forecast":
        raise ValueError("get_forecast requires a forecast AnnualRequest.")
    if forecasts is not None and primary_kpis is not None:
        raise ValueError("Supply either forecasts or primary_kpis, not both.")

    def error(reason: str) -> AnnualResult:
        return AnnualResult(request=request, status="error", reason=reason)

    expected_last = None
    if primary_kpis is not None:
        # Reuse the analytics tool's per-target coverage without running a model.
        coverage = get_actual(replace(request, kind="actual"), primary_kpis=primary_kpis)
        expected_last = coverage.history_end_year
        if coverage.status == "error" or expected_last is None:
            return error(coverage.reason or "Cannot determine the observed years.")
        if request.year != expected_last + 1:
            return _outside_horizon(request, expected_last)

    if forecasts is None:
        try:
            if primary_kpis is None:
                forecasts = run_forecasting()
            else:
                forecasts = run_forecasting(primary_kpis=primary_kpis)
        except (KeyError, ValueError, TypeError):
            return error("The forecasting engine could not validate the data.")
        except Exception as exc:
            # Driver errors may wrap a socket exception. Never expose credentials.
            if isinstance(exc, OSError) or isinstance(exc.__cause__, OSError):
                return error("Could not access the forecasting data source.")
            return error("The forecasting engine failed to run.")

    try:
        return _read_result(request, forecasts, expected_last)
    except (KeyError, TypeError, ValueError, IndexError, AttributeError):
        return error("Missing or inconsistent forecast output for the requested target.")


def compare_actual_to_forecast(
    actual: AnnualResult, forecast: AnnualResult
) -> ForecastComparison:
    """Compare the last observation with its next-year exploratory estimate."""
    if (
        not isinstance(actual, AnnualResult) or actual.request.kind != "actual"
        or not isinstance(forecast, AnnualResult) or forecast.request.kind != "forecast"
    ):
        raise ValueError("Expected an actual result followed by a forecast result.")

    def error(reason: str) -> ForecastComparison:
        return ForecastComparison(
            status="error", actual=actual, forecast=forecast, reason=reason,
        )

    if actual.request.target != forecast.request.target:
        return error("Cannot compare different targets.")

    for result in (actual, forecast):
        if result.status in ("error", "unavailable", "abstained"):
            return ForecastComparison(
                status=result.status, actual=actual, forecast=forecast, reason=result.reason,
            )

    if actual.request.year + 1 != forecast.request.year:
        return error("The baseline must immediately precede the forecast year.")
    if actual.history_end_year not in (None, forecast.history_end_year):
        return error("The observations and forecast have different history cutoffs.")

    base, estimate = actual.evidence, forecast.evidence
    if (
        base is None or estimate is None
        or base.unit != estimate.unit or base.scope != estimate.scope
        or not set(base.source_files).issubset(estimate.source_files)
    ):
        return error("The baseline and forecast have incompatible evidence.")

    if actual.value is None or forecast.value is None:
        return error("Both counts are required for a comparison.")
    difference = forecast.value - actual.value
    if actual.value == 0:
        return ForecastComparison(
            status="compared", actual=actual, forecast=forecast, difference=difference,
            reason="Percentage change is undefined for a zero baseline.",
        )

    pct = float(calculate_percentage(
        pd.Series([difference]), pd.Series([actual.value])
    ).iloc[0])
    if not isfinite(pct):
        return error("The percentage change is not finite.")
    return ForecastComparison(
        status="compared", actual=actual, forecast=forecast,
        difference=difference, difference_pct=pct,
    )
