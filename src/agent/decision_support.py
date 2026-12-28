"""Review observed changes and evaluate user-supplied percentage assumptions."""

from collections.abc import Mapping
from dataclasses import dataclass
from math import isclose
from typing import Literal

import pandas as pd

from src.agent import analytics_tool as analytics
from src.agent.contracts import AnnualResult


def valid_assumption(basis_points: object) -> bool:
    """A signed change in hundredths of a percent. A count cannot go below zero."""
    return type(basis_points) is int and -10_000 <= basis_points <= 999_999


@dataclass(frozen=True, slots=True)
class Scenario:
    """A hypothetical count relative to one observation, with no target date."""

    baseline: AnnualResult
    basis_points: int

    def __post_init__(self) -> None:
        if not isinstance(self.baseline, AnnualResult) or self.baseline.status != "observed":
            raise ValueError("A scenario needs an observed baseline.")
        if not valid_assumption(self.basis_points):
            raise ValueError("Invalid scenario assumption.")

    @property
    def value(self) -> int:
        # Use integer arithmetic and round the final nonnegative count half up.
        return (self.baseline.value * (10_000 + self.basis_points) + 5_000) // 10_000

    @property
    def difference(self) -> int:
        return self.value - self.baseline.value

    @property
    def percent(self) -> str:
        whole, fraction = divmod(abs(self.basis_points), 100)
        return f"{whole}.{fraction:02d}".rstrip("0").rstrip(".") + "%"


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
