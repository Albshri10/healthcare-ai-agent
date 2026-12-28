"""Review recent changes in one observed population. No risk scores or forecasts."""

from collections.abc import Mapping
from dataclasses import dataclass
from math import isclose
from typing import Literal

import pandas as pd

from src.agent import analytics_tool as analytics


@dataclass(frozen=True, slots=True)
class ChangeReview:
    """Pattern across the last two annual comparisons ending in the requested year."""

    pattern: Literal["continued", "reversed", "after_flat", "flat", "limited"]
    prior: analytics.YearOverYear | None = None
    leaders: tuple[analytics.ComponentChange, ...] = ()


def _checked_delta(change: analytics.YearOverYear) -> int:
    """Reject inconsistent evidence before suggesting what to investigate."""
    left, right = change.previous, change.current
    if (change.status != "observed" or left is None or left.status != "observed"
            or right.status != "observed" or left.value == 0
            or right.request.year != left.request.year + 1
            or right.request.target != left.request.target or change.yoy_pct is None):
        raise ValueError("Expected consecutive observed counts with a nonzero baseline.")
    delta = right.value - left.value
    if not isclose(change.yoy_pct, delta / left.value * 100, rel_tol=1e-10):
        raise ValueError("The annual change does not agree with the observations.")
    return delta


def review_change(
    change: analytics.YearOverYear,
    components: tuple[analytics.ComponentChange, ...],
    *,
    primary_kpis: Mapping[str, pd.DataFrame],
) -> ChangeReview:
    """Use only the same snapshot. A gap cannot become evidence of persistence."""
    delta = _checked_delta(change)
    if not delta:
        return ChangeReview("flat")
    leaders = ()
    if components:
        if sum(row.difference for row in components) != delta:
            raise ValueError("Component changes do not match the annual total.")
        # Rank absolute counts in the direction of the net change. Keep ties.
        lead = (max if delta > 0 else min)(row.difference for row in components)
        leaders = tuple(row for row in components if row.difference == lead)

    prior = analytics.get_year_over_year(change.previous.request, primary_kpis=primary_kpis)
    if prior.current != change.previous:
        raise ValueError("Annual comparisons must share their middle observation.")
    if prior.status == "unavailable":
        return ChangeReview("limited", leaders=leaders)
    earlier = _checked_delta(prior)
    if not earlier:
        return ChangeReview("after_flat", prior, leaders)
    return ChangeReview("continued" if delta * earlier > 0 else "reversed", prior, leaders)
