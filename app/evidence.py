"""Request-scoped annual tables and chart evidence for the chat endpoint."""

from pathlib import PureWindowsPath

import pandas as pd

from src.agent.analytics_tool import get_actual
from src.agent.contracts import AnnualRequest
from src.agent.decision_loop import AgentResult
from src.analytics import primary_kpis


def load_primary_data():
    # Importing the application or asking for clarification needs no SQL connection.
    from src.analytics import queries

    return queries.load_primary_data()


_TABLES = {
    "total_inpatients": "inpatients_annual",
    "total_workforce": "phc_workforce_annual",
}
_CALCULATIONS = {
    "inpatients_annual": primary_kpis.calculate_inpatients_annual_kpis,
    "phc_workforce_annual": primary_kpis.calculate_phc_workforce_annual_kpis,
    "inpatients_sector": primary_kpis.calculate_inpatients_sector_kpis,
    "phc_workforce_category": primary_kpis.calculate_phc_workforce_category_kpis,
}


class TurnTables(dict[str, pd.DataFrame]):
    """Implement the existing tools' dict interface lazily for a single turn.

    The agent decides whether to read a table at all. Forecasts can request
    both validated tables. The chart only reads already calculated tables.
    """

    def __init__(self):
        super().__init__()
        self._datasets = None
        self.load_failed = False

    def __missing__(self, key):
        calculate = _CALCULATIONS[key]
        if self._datasets is None:
            try:
                self._datasets = load_primary_data()
            except Exception:
                self.load_failed = True
                raise
        table = calculate(self._datasets)
        self[key] = table
        return table

    def get(self, key, default=None):
        # dict.get normally bypasses __missing__. Invalid datasets must raise.
        return self[key] if key in _CALCULATIONS else default


def build_report(result: AgentResult, tables: TurnTables) -> dict | None:
    """Use validated counts only, ending at the year covered by this answer."""
    if result.status not in ("observed", "forecasted", "compared"):
        return None
    last = result.forecast or result.actual
    if last is None or not last.evidence or last.value is None:
        return None

    target = last.request.target
    key = _TABLES[target]
    if key not in tables:
        return None
    # A plain dict prevents rendering from triggering a new calculation.
    cached = {key: tables[key]}
    years = sorted(int(year) for year in cached[key]["year"] if year < last.request.year)
    rows = []
    for year in years:
        request = AnnualRequest(target=target, year=year, kind="actual")
        point = get_actual(request, primary_kpis=cached)
        if point.status != "observed":
            return None
        rows.append(point)
    rows.append(last)

    percent = None
    if result.comparison is not None:
        percent = result.comparison.difference_pct
    elif result.year_over_year is not None:
        percent = result.year_over_year.yoy_pct

    display_pct = None
    if percent is not None:
        display_pct = "<0.01%" if 0 < abs(percent) < 0.01 else f"{abs(percent):.2f}%"

    return {
        "target": target,
        "history_end_year": last.history_end_year,
        "unit": last.evidence.unit,
        "scope": last.evidence.scope,
        "points": [
            {
                "year": row.request.year,
                "kind": row.request.kind,
                "value": row.value,
                "display": f"{row.value:,.0f}",
            }
            for row in rows
        ],
        "comparison": result.comparison is not None or result.year_over_year is not None,
        "change_pct": percent,
        "display_pct": display_pct,
        "method": last.selected_model,
        "sources": list(dict.fromkeys(
            PureWindowsPath(name).name
            for row in rows for name in row.evidence.source_files
        )),
    }
