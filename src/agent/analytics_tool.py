"""Read observed annual counts and existing YoY KPIs from a primary KPI group.

Pass analytics["primary"] or a mapping containing only the required annual
table. The caller owns the snapshot and can reuse it for forecasting.
These functions do not query the database, mutate inputs or run forecasts.
"""

from collections.abc import Mapping
from dataclasses import dataclass, replace
from math import isfinite
from numbers import Integral, Real
from typing import Literal, NamedTuple

import pandas as pd

from src.agent.contracts import AnnualEvidence, AnnualRequest, AnnualResult, Target


class _Columns(NamedTuple):
    table: str
    count: Target
    unit: str
    source: str
    yoy: str


_COLUMNS = {
    fields.count: fields
    for fields in (
        _Columns(
            "inpatients_annual", "total_inpatients", "inpatients_unit",
            "inpatients_source_file", "inpatients_yoy_pct",
        ),
        _Columns(
            "phc_workforce_annual", "total_workforce", "workforce_unit",
            "source_files", "workforce_yoy_pct",
        ),
    )
}


@dataclass(frozen=True, slots=True, kw_only=True)
class YearOverYear:
    """Keep the two source counts separate from the percentage reported by analytics."""

    status: Literal["observed", "unavailable", "error"]
    current: AnnualResult
    previous: AnnualResult | None = None
    yoy_pct: float | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class ComponentChange:
    group: str
    difference: int
    sources: tuple[str, ...]


def get_components(change: YearOverYear, table: pd.DataFrame | None) -> tuple[ComponentChange, ...]:
    """Reconcile two exclusive partitions with the annual evidence, never with forecasts."""
    if table is None:
        return ()  # A caller may supply just an annual KPI table.
    now, before = change.current, change.previous
    if change.status != "observed" or before is None:
        raise ValueError("Expected a verified pair of observations.")
    staff = now.request.target == "total_workforce"
    group, value, unit, source = (
        ("category_name", "category_workforce", "workforce_unit", "category_source_files")
        if staff else ("sector_name", "inpatient_count", "sector_inpatients_unit", "sector_source_file")
    )
    expected = ({"Physicians", "Dentists", "Nurses", "Midwives", "Pharmacists", "Allied health Personnel"}
                if staff else {"MoH", "Private Sector", "Other Governmental Sector"})

    def partition(row):
        part = table.loc[table["year"].eq(row.request.year)]
        if (not part[group].is_unique or set(part[group]) != expected
                or not part[unit].eq("count").all() or not part["scope"].eq(row.evidence.scope).all()):
            raise ValueError("Invalid breakdown coverage.")
        counts, files = {}, {}
        for key, number, names in part[[group, value, source]].itertuples(index=False, name=None):
            counts[key] = _as_count(number)
            names = names if staff else (names,)
            if (counts[key] < 0 or not isinstance(names, tuple) or not names
                    or not all(isinstance(n, str) and n.strip() for n in names)):
                raise ValueError("Invalid component evidence.")
            files[key] = names
        if sum(counts.values()) != row.value:
            raise ValueError("Components do not reconcile to the observed count.")
        return counts, files

    left, first = partition(before)
    right, last = partition(now)
    return tuple(
        ComponentChange(k, right[k] - left[k], tuple(dict.fromkeys(first[k] + last[k])))
        for k in sorted(expected)
    )


def _as_count(value: object) -> int:
    """Convert pandas numeric scalars without silently truncating fractions."""
    if isinstance(value, bool) or not isinstance(value, Real):
        raise ValueError("Invalid count type.")
    if not isinstance(value, Integral) and (not isfinite(value) or value % 1 != 0):
        raise ValueError("Expected a finite whole count.")
    return int(value)


def get_actual(
    request: AnnualRequest, *, primary_kpis: Mapping[str, pd.DataFrame]
) -> AnnualResult:
    """Read exactly the requested year. Missing observations differ from bad inputs."""
    if not isinstance(request, AnnualRequest) or request.kind != "actual":
        raise ValueError("get_actual requires an actual AnnualRequest.")

    def error(reason: str) -> AnnualResult:
        return AnnualResult(request=request, status="error", reason=reason)

    if not isinstance(primary_kpis, Mapping):
        return error("Expected a mapping of primary KPI tables.")
    fields = _COLUMNS[request.target]
    table = primary_kpis.get(fields.table)
    if not isinstance(table, pd.DataFrame) or table.empty:
        return error(f"Missing or empty primary table: {fields.table}.")
    if not table.columns.is_unique:
        return error(f"Duplicate columns in {fields.table}.")
    required = {"year", fields.count, fields.unit, fields.source, "scope"}
    missing = required.difference(table.columns)
    if missing:
        return error(f"Missing columns in {fields.table}: {', '.join(sorted(missing))}.")

    years = table["year"]
    if (
        not pd.api.types.is_integer_dtype(years)
        or years.isna().any()
        or (years <= 0).any()
        or not years.is_unique
    ):
        return error(f"Invalid or duplicate years in {fields.table}.")

    latest = int(years.max())
    matches = table.loc[years.eq(request.year)]
    if matches.empty:
        return AnnualResult(
            request=request, status="unavailable", history_end_year=latest,
            reason=f"No observation for {request.target} in {request.year}.",
        )

    row = matches.iloc[0]
    files = row[fields.source]
    if fields.count == "total_inpatients":
        files = (files,)

    try:
        evidence = AnnualEvidence(
            target=fields.count, year=int(row["year"]), scope=row["scope"],
            unit=row[fields.unit], source_files=files,
        )
        return AnnualResult(
            request=request, status="observed", evidence=evidence,
            value=_as_count(row[fields.count]), history_end_year=latest,
        )
    except (TypeError, ValueError, OverflowError):
        return error(f"Invalid count or metadata in {fields.table} for {request.year}.")


def get_year_over_year(
    request: AnnualRequest, *, primary_kpis: Mapping[str, pd.DataFrame]
) -> YearOverYear:
    """Read the analytics percentage for consecutive years, without recomputing it."""
    current = get_actual(request, primary_kpis=primary_kpis)
    if current.status in ("unavailable", "error"):
        return YearOverYear(
            status=current.status, current=current, reason=current.reason,
        )
    if request.year == 1:
        return YearOverYear(
            status="unavailable", current=current, reason="No preceding year.",
        )

    previous = get_actual(
        replace(request, year=request.year - 1), primary_kpis=primary_kpis
    )
    if previous.status in ("unavailable", "error"):
        return YearOverYear(
            status=previous.status, current=current, previous=previous,
            reason=previous.reason,
        )
    if previous.value == 0:
        return YearOverYear(
            status="unavailable", current=current, previous=previous,
            reason="Year-over-year change is undefined for a zero baseline.",
        )

    fields = _COLUMNS[request.target]
    table = primary_kpis[fields.table]
    if fields.yoy in table.columns:
        change = table.loc[table["year"].eq(request.year), fields.yoy].iloc[0]
        if (
            isinstance(change, Real)
            and not isinstance(change, bool)
            and isfinite(change)
            and change >= -100
        ):
            return YearOverYear(
                status="observed", current=current, previous=previous,
                yoy_pct=float(change),
            )

    return YearOverYear(
        status="error", current=current, previous=previous,
        reason=f"Missing or invalid {fields.yoy} for {request.year}.",
    )
