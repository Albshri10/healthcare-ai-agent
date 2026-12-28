"""Bounded decisions for one structured annual healthcare question.

The caller resolves language and relative dates. For compare_next_year, year
is the actual baseline; for year_over_year, it is the later observation.
For actual and forecast, year is the exact year requested. For what_if,
year identifies the observation used to scale the hypothetical count.
"""

from dataclasses import dataclass, replace
from typing import Literal, get_args

import pandas as pd

from src.agent import analytics_tool, decision_support, forecasting_tool
from src.agent.contracts import AnnualRequest, AnnualResult, Status, Target
from src.analytics import primary_kpis as kpi


Intent = Literal["actual", "year_over_year", "forecast", "compare_next_year",
                 "explain_change", "review_change", "what_if"]
Action = Literal[
    "get_actual", "get_year_over_year", "get_forecast", "compare_actual_to_forecast", "get_components",
    "review_change", "apply_scenario",
]
LabelTopic = Literal["actual", "forecast", "actual_vs_forecast"]
Outcome = Literal[Status, "compared", "needs_clarification", "unsupported", "explained",
                  "explained_change", "reviewed_change", "scenario", "chat"]
_MAX_CALLS = 3

_FIRST_ACTION: dict[Intent, Action] = {
    "actual": "get_actual",
    "what_if": "get_actual",
    "year_over_year": "get_year_over_year",
    "explain_change": "get_year_over_year",
    "review_change": "get_year_over_year",
    "forecast": "get_forecast",
    "compare_next_year": "get_actual",
}


@dataclass(frozen=True, slots=True)
class ToolStep:
    """One tool attempt. For comparisons, other_year is the baseline."""

    tool: Action
    target: Target
    year: int
    status: str
    other_year: int | None = None


@dataclass(frozen=True, slots=True, kw_only=True)
class AgentResult:
    """Keep any verified observation when a later step cannot complete."""

    status: Outcome
    trace: tuple[ToolStep, ...] = ()
    reason: str | None = None
    missing_fields: tuple[str, ...] = ()
    actual: AnnualResult | None = None
    forecast: AnnualResult | None = None
    year_over_year: analytics_tool.YearOverYear | None = None
    comparison: forecasting_tool.ForecastComparison | None = None
    topic: LabelTopic | None = None
    components: tuple[analytics_tool.ComponentChange, ...] = ()
    review: decision_support.ChangeReview | None = None
    scenario: decision_support.Scenario | None = None


def _load_data() -> dict[str, pd.DataFrame]:
    # Keep offline runs and requests for clarification independent of PostgreSQL.
    from src.analytics.queries import load_primary_data

    return load_primary_data()


def _build_table(
    target: Target, data: dict[str, pd.DataFrame]
) -> dict[str, pd.DataFrame]:
    """Calculate one series using the existing primary analytics functions."""
    if target == "total_inpatients":
        return {"inpatients_annual": kpi.calculate_inpatients_annual_kpis(data)}
    if target == "total_workforce":
        return {"phc_workforce_annual": kpi.calculate_phc_workforce_annual_kpis(data)}
    raise ValueError("No annual table for this target.")


def _validate_change(change: analytics_tool.YearOverYear, request: AnnualRequest) -> None:
    """Check the identities of both observations without recomputing the KPI."""
    if not isinstance(change, analytics_tool.YearOverYear) or change.current.request != request:
        raise ValueError("Mismatched current observation.")
    if change.previous is not None and (
        request.year == 1
        or change.previous.request != replace(request, year=request.year - 1)
    ):
        raise ValueError("Mismatched previous observation.")
    if change.status == "observed" and (
        change.current.status != "observed"
        or change.previous is None
        or change.previous.status != "observed"
        or change.yoy_pct is None
    ):
        raise ValueError("Incomplete year-over-year evidence.")


def _failure_reason(exc: Exception) -> str:
    """Avoid putting connection settings or raw exception text in the answer."""
    if isinstance(exc, OSError) or isinstance(exc.__cause__, OSError):
        return "Could not access the primary data source."
    if isinstance(exc, (TypeError, ValueError, KeyError)):
        return "The annual data or tool response failed validation."
    return "The requested operation could not be completed."


def run_agent(
    *,
    intent: Intent | None = None,
    target: Target | None = None,
    year: int | None = None,
    basis_points: int | None = None,
    primary_kpis: dict[str, pd.DataFrame] | None = None,
) -> AgentResult:
    """Resolve one goal, checking each tool outcome before choosing the next.

    A supplied snapshot is authoritative. Never fall back to the live database
    if it is incomplete. Otherwise load only once within this invocation.
    """
    if intent is not None and intent not in get_args(Intent):
        return AgentResult(status="unsupported", reason="Unsupported annual question.")
    if target is not None and target not in get_args(Target):
        return AgentResult(status="unsupported", reason="Unsupported annual target.")
    if intent == "what_if":
        if not decision_support.valid_assumption(basis_points):
            return AgentResult(status="needs_clarification", missing_fields=("basis_points",))
    elif basis_points is not None:
        return AgentResult(status="unsupported", reason="Unexpected scenario assumption.")

    fields = {"intent": intent, "target": target, "year": year}
    missing = tuple(name for name, value in fields.items() if value is None)
    if intent is None or target is None or year is None:
        return AgentResult(
            status="needs_clarification", missing_fields=missing,
            reason=f"Please specify: {', '.join(missing)}.",
        )
    if type(year) is not int or year < 1:
        return AgentResult(
            status="needs_clarification", missing_fields=("year",),
            reason="Please specify a positive integer year.",
        )

    action = _FIRST_ACTION[intent]
    request = AnnualRequest(
        target=target, year=year, kind="forecast" if intent == "forecast" else "actual",
    )
    trace: list[ToolStep] = []
    actual: AnnualResult | None = None
    forecast: AnnualResult | None = None
    change: analytics_tool.YearOverYear | None = None
    comparison: forecasting_tool.ForecastComparison | None = None
    components = ()
    review = None
    scenario = None
    data = None

    def finish(status: Outcome, reason: str | None = None) -> AgentResult:
        return AgentResult(
            status=status, trace=tuple(trace), reason=reason,
            actual=actual, forecast=forecast, year_over_year=change, comparison=comparison,
            components=components, review=review, scenario=scenario,
        )

    while len(trace) < _MAX_CALLS:
        if any(step.tool == action for step in trace):
            return finish("error", "Repeated tool call blocked.")

        other_year = None
        try:
            if action in ("get_actual", "get_year_over_year"):
                if primary_kpis is None:
                    data = _load_data()
                    primary_kpis = _build_table(target, data)
                if action == "get_year_over_year":
                    other_year = year - 1 if year > 1 else None
                    result = analytics_tool.get_year_over_year(
                        request, primary_kpis=primary_kpis
                    )
                    _validate_change(result, request)
                    change = result
                    actual = result.current
                else:
                    result = analytics_tool.get_actual(request, primary_kpis=primary_kpis)
                    if not isinstance(result, AnnualResult) or result.request != request:
                        raise ValueError("Mismatched observation.")
                    actual = result

            elif action == "apply_scenario":
                if actual is None or basis_points is None:
                    raise ValueError("Missing scenario inputs.")
                scenario = decision_support.Scenario(actual, basis_points)
                trace.append(ToolStep(action, target, year, "scenario"))
                return finish("scenario")

            elif action == "get_components":
                if not change or change.status != "observed":
                    raise ValueError("Expected a year-over-year change.")
                staff = target == "total_workforce"
                if data is not None:
                    calculate = (kpi.calculate_phc_workforce_category_kpis if staff
                                 else kpi.calculate_inpatients_sector_kpis)
                    table = calculate(data)
                else:
                    # The web adapter calculates this lazily from the same SQL read.
                    table = primary_kpis.get("phc_workforce_category" if staff else "inpatients_sector")
                components = analytics_tool.get_components(change, table)
                trace.append(ToolStep(action, target, year, "observed" if components else "unavailable", year - 1))
                if intent == "review_change":
                    action = "review_change"
                    continue
                return finish("explained_change")

            elif action == "review_change":
                if change is None or primary_kpis is None:
                    raise ValueError("Missing annual evidence.")
                review = decision_support.review_change(change, components, primary_kpis=primary_kpis)
                first = review.prior.previous.request.year if review.prior else year - 1
                trace.append(ToolStep(action, target, year, review.pattern, first))
                return finish("reviewed_change")

            elif action == "get_forecast":
                # The engine needs both series. Only complete a snapshot we own,
                # and only after confirming that a comparison is possible.
                if data is not None and primary_kpis is not None:
                    for other in get_args(Target):
                        if other != target:
                            primary_kpis.update(_build_table(other, data))
                result = forecasting_tool.get_forecast(request, primary_kpis=primary_kpis)
                if not isinstance(result, AnnualResult) or result.request != request:
                    raise ValueError("Mismatched forecast.")
                forecast = result

            elif action == "compare_actual_to_forecast":
                if actual is None or forecast is None:
                    return finish("error", "Both results are required to compare.")
                other_year = year
                result = forecasting_tool.compare_actual_to_forecast(actual, forecast)
                if (
                    not isinstance(result, forecasting_tool.ForecastComparison)
                    or result.actual != actual
                    or result.forecast != forecast
                ):
                    raise ValueError("Mismatched comparison.")
                comparison = result
            else:
                return finish("error", "Tool prerequisites are missing.")

        except Exception as exc:
            trace.append(ToolStep(action, target, request.year, "error", other_year))
            return finish("error", _failure_reason(exc))

        trace.append(ToolStep(action, target, request.year, result.status, other_year))
        if result.status in ("error", "unavailable", "abstained"):
            return finish(result.status, result.reason)

        if intent == "what_if":
            action = "apply_scenario"
            continue
        if intent in ("explain_change", "review_change"):
            if change.yoy_pct != 0:
                action = "get_components"
            elif intent == "review_change":
                action = "review_change"
            else:
                return finish("explained_change")
            continue
        if intent != "compare_next_year" or action == "compare_actual_to_forecast":
            return finish(result.status, result.reason)

        if action == "get_actual" and actual is not None and actual.status == "observed":
            if actual.history_end_year is None:
                return finish("error", "Cannot verify the last observed year.")
            if actual.history_end_year != year:
                return finish(
                    "unavailable",
                    f"The requested estimate is for {year + 1}. The engine only "
                    f"estimates {actual.history_end_year + 1} for this target.",
                )
            request = replace(request, kind="forecast", year=year + 1)
            action = "get_forecast"
        elif action == "get_forecast" and result.status == "forecasted":
            action = "compare_actual_to_forecast"
        else:
            return finish("error", "Unexpected outcome for this decision.")

    return finish("error", "Tool call limit reached.")
