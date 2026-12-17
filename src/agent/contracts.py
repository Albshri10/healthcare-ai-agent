"""Validated inputs and outputs for the agent's annual count tools.

Each request names one target and one resolved year. A comparison uses two
results. Adapters copy evidence from the actual tool output, independently
of what the user requested. No database, model or calendar is accessed here.
"""

from dataclasses import dataclass
from math import isfinite
from typing import Literal, get_args


Target = Literal["total_inpatients", "total_workforce"]
Kind = Literal["actual", "forecast"]
Status = Literal["observed", "forecasted", "abstained", "unavailable", "error"]

# The same count unit can describe different populations.
_SCOPES: dict[Target, str] = {
    "total_inpatients": "KSA hospitals - all health sectors",
    "total_workforce": "MoH primary healthcare centers",
}


def _check_year(year: int) -> None:
    if type(year) is not int or year < 1:
        raise ValueError("Expected a positive integer year.")


def _has_text(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


@dataclass(frozen=True, slots=True, kw_only=True)
class AnnualRequest:
    """An unambiguous count request, after any necessary clarification."""

    target: Target
    year: int
    kind: Kind

    def __post_init__(self) -> None:
        if self.target not in get_args(Target):
            raise ValueError("Unsupported annual target.")
        if self.kind not in get_args(Kind):
            raise ValueError("Expected 'actual' or 'forecast'.")
        _check_year(self.year)


@dataclass(frozen=True, slots=True, kw_only=True)
class AnnualEvidence:
    """Metadata from the observed row or the forecasting engine."""

    target: Target
    year: int
    scope: str
    unit: Literal["count"]
    source_files: tuple[str, ...]

    def __post_init__(self) -> None:
        _check_year(self.year)
        if self.target not in get_args(Target) or self.scope != _SCOPES[self.target]:
            raise ValueError("Unexpected target or population scope.")
        if self.unit != "count":
            raise ValueError("Expected a count, not a rate or percentage.")
        if not isinstance(self.source_files, tuple) or not self.source_files:
            raise ValueError("Expected a non-empty tuple of source filenames.")
        if not all(_has_text(name) for name in self.source_files):
            raise ValueError("Every source filename must be non-blank.")


@dataclass(frozen=True, slots=True, kw_only=True)
class AnnualResult:
    """One tool outcome. Only observed and forecasted outcomes carry numbers."""

    request: AnnualRequest
    status: Status
    evidence: AnnualEvidence | None = None
    value: int | float | None = None
    reason: str | None = None
    history_end_year: int | None = None
    selected_model: str | None = None
    limitation: str | None = None
    use: Literal["exploratory"] | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.request, AnnualRequest):
            raise TypeError("Expected an AnnualRequest.")
        if self.status not in get_args(Status):
            raise ValueError("Unknown annual result status.")
        if self.history_end_year is not None:
            _check_year(self.history_end_year)
        if self.reason is not None and not _has_text(self.reason):
            raise ValueError("A supplied reason must be non-blank.")

        if self.status in ("abstained", "unavailable", "error"):
            if self.value is not None or not _has_text(self.reason):
                raise ValueError("A non-numeric outcome needs a reason and no value.")

        is_forecast = self.status in ("forecasted", "abstained")
        if not is_forecast and any(
            item is not None for item in (self.use, self.selected_model, self.limitation)
        ):
            raise ValueError("Unexpected forecast metadata.")

        if self.status in ("unavailable", "error"):
            if self.evidence is not None:
                raise ValueError("No result row is available for this status.")
            return

        if not isinstance(self.evidence, AnnualEvidence):
            raise ValueError("Missing tool evidence.")
        if (
            self.evidence.target != self.request.target
            or self.evidence.year != self.request.year
        ):
            raise ValueError("Tool output does not match the requested target and year.")

        if self.status == "observed":
            self._check_observation()
        else:
            self._check_forecast()

    def _check_observation(self) -> None:
        if self.request.kind != "actual":
            raise ValueError("An observation cannot answer a forecast request.")
        if type(self.value) is not int or self.value < 0:
            raise ValueError("An actual count must be a non-negative integer.")
        if self.history_end_year is not None and self.request.year > self.history_end_year:
            raise ValueError("Observed year is beyond the reported history.")

    def _check_forecast(self) -> None:
        if self.request.kind != "forecast":
            raise ValueError("A forecast cannot answer an actual count request.")
        if self.history_end_year is None or self.request.year != self.history_end_year + 1:
            raise ValueError("Only the year after the last observation is supported.")
        if self.use != "exploratory" or not _has_text(self.limitation):
            raise ValueError("Expected exploratory use and a stated forecast limitation.")
        if self.selected_model is not None and not _has_text(self.selected_model):
            raise ValueError("Invalid model name.")
        if self.status == "abstained":
            return  # A model name may remain for audit even without an estimate.

        if not _has_text(self.selected_model):
            raise ValueError("A forecasted result needs the selected model.")
        if type(self.value) not in (int, float) or self.value < 0:
            raise ValueError("Expected a non-negative numeric estimate.")
        if isinstance(self.value, float) and not isfinite(self.value):
            raise ValueError("An estimate must be finite.")
