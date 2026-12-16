"""Select an exploratory one-year count model from one target's evaluation."""

from math import isclose, isfinite
from numbers import Integral, Real

import pandas as pd


# A single test year gives only one error per model, with MAE equal to RMSE.
# This is a comparison minimum, not a statistical guarantee.
MIN_TEST_YEARS = 2


def _comparison_context(summary: pd.DataFrame) -> dict:
    """Reject comparisons across different years, populations or data sources."""
    if not isinstance(summary, pd.DataFrame) or summary.empty:
        raise ValueError("Expected a non-empty evaluation summary for one target.")
    if not summary.columns.is_unique:
        raise ValueError("Duplicate evaluation columns.")

    common = ["method", "horizon_years", "test_years", "unit", "scope", "source_files"]
    required = common + ["model", "folds", "valid_folds", "status", "mae", "rmse"]
    missing = set(required) - set(summary.columns)
    if missing:
        raise ValueError(f"Missing evaluation columns: {sorted(missing)}.")
    if summary[common].isna().any().any():
        raise ValueError("Missing evaluation context.")
    context = summary[common].iloc[0].to_dict()
    for key, value in context.items():
        if any(other != value for other in summary[key]):
            raise ValueError(f"Cannot compare models with different {key}.")

    if (
        context["method"] != "expanding_window"
        or isinstance(context["horizon_years"], bool)
        or context["horizon_years"] != 1
    ):
        raise ValueError("Expected one-year expanding-window evaluation.")
    scope, sources = context["scope"], context["source_files"]
    if context["unit"] != "count" or not isinstance(scope, str) or not scope.strip():
        raise ValueError("Expected counts for one named healthcare scope.")
    if not isinstance(sources, tuple) or not sources or not all(
        isinstance(name, str) and name.strip() for name in sources
    ):
        raise ValueError("Invalid evaluation source files.")
    years = context["test_years"]
    if not isinstance(years, tuple) or not years or not all(
        isinstance(y, Integral) and not isinstance(y, bool) and y > 0 for y in years
    ):
        raise ValueError("Expected a tuple of positive integer test years.")
    years = tuple(map(int, years))
    if years != tuple(range(years[0], years[0] + len(years))):
        raise ValueError("Test years must be unique, consecutive and ordered.")
    context["test_years"] = years
    return context


def select_model(summary: pd.DataFrame) -> dict:
    """Use evaluate_models(history)["summary"] without reloading or refitting.

    Require a complete naive baseline and at least one complete alternative.
    Select only a unique joint minimum of MAE and RMSE at full precision.
    Abstain on conflicting rankings or unresolved ties. The caller retains
    the complete comparison and must check the final forecast's own status.
    """
    context = _comparison_context(summary)
    years = context["test_years"]
    scores = {}
    excluded = []
    names = summary["model"]
    if not all(isinstance(name, str) and name.strip() for name in names):
        raise ValueError("Missing or invalid model name.")
    if not names.is_unique:
        raise ValueError("Expected a unique, non-empty name for each model.")
    if not summary["status"].isin(["complete", "incomplete"]).all():
        raise ValueError("Unknown or missing evaluation status.")

    for row in summary.itertuples(index=False):
        counts = (row.folds, row.valid_folds)
        if not all(isinstance(n, Integral) and not isinstance(n, bool) for n in counts):
            raise ValueError(f"{row.model}: Invalid fold counts.")
        if row.folds != len(years) or not 0 <= row.valid_folds <= row.folds:
            raise ValueError(f"{row.model}: Fold counts do not match test years.")
        if row.status == "incomplete":
            excluded.append(row.model)
            continue
        if row.valid_folds != row.folds:
            raise ValueError(f"{row.model}: Incomplete test coverage marked complete.")
        if not all(
            isinstance(x, Real) and not isinstance(x, bool) and isfinite(x) and x >= 0
            for x in (row.mae, row.rmse)
        ):
            raise ValueError(f"{row.model}: Invalid MAE or RMSE.")
        scores[row.model] = (float(row.mae), float(row.rmse))

    decision = {
        **context,
        "status": "abstained",
        "selected_model": None,
        "mae": None,
        "rmse": None,
        "excluded_models": tuple(sorted(excluded)),
        "use": "exploratory",
        "limitation": (
            f"Annual test periods: {len(years)}. The reported scores were used "
            "for selection. Future accuracy has not been independently verified."
        ),
    }
    if len(years) < MIN_TEST_YEARS:
        decision["reason"] = "Too few observed test years for a repeated comparison."
    elif "naive" not in scores:
        decision["reason"] = "The naive baseline lacks a complete evaluation."
    elif len(scores) < 2:
        decision["reason"] = "No complete alternative to the naive baseline."
    else:
        best_mae = min(mae for mae, _ in scores.values())
        best_rmse = min(rmse for _, rmse in scores.values())
        # Ignore floating-point noise without rounding scores for display.
        winners = [
            name for name, (mae, rmse) in scores.items()
            if isclose(mae, best_mae, rel_tol=1e-12, abs_tol=1e-12)
            and isclose(rmse, best_rmse, rel_tol=1e-12, abs_tol=1e-12)
        ]
        if len(winners) == 1:
            winner = winners[0]
            decision.update(
                status="selected", selected_model=winner,
                mae=scores[winner][0], rmse=scores[winner][1],
                reason=f"{winner} achieved the lowest MAE and RMSE on the same test years.",
            )
        elif winners:
            decision["reason"] = "Multiple models tied on both MAE and RMSE."
        else:
            decision["reason"] = "MAE and RMSE favor different models."
    return decision
