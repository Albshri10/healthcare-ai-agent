r"""08.07.12: live local parsing and real tools on the fixed offline test snapshot.

Run from the project root with python -I -B .\scripts\check_agent_questions.py
Use the unchanged 08.07.11 question bank. No live database is needed.
"""

from collections import Counter
from math import isclose
from pathlib import Path
import runpy
from statistics import median
import sys
from unittest.mock import patch

from pandas.testing import assert_frame_equal


ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from src.agent import decision_loop, intent_parser
from src.analytics.metrics import calculate_yoy_growth
from src.forecasting import forecasting_engine


def _load_cases():
    bank = runpy.run_path(str(ROOT / "scripts" / "check_local_intents.py"))
    rows = []
    for name, prefix in (("PAIRS", ""), ("NEW_PAIRS", "NEW-"), ("SCOPE_PAIRS", "SCOPE-")):
        rows.extend(bank["cases"](bank[name], prefix))
    if len(rows) != 48 or len({row[0] for row in rows}) != 48:
        raise ValueError("Expected the 48 independent cases from 08.07.11.")
    return rows


def _snapshot():
    fixture = runpy.run_path(str(ROOT / "tests" / "test_forecasting.py"))
    tables = fixture["_primary_kpis"]()
    for table, count, change in (
        ("inpatients_annual", "total_inpatients", "inpatients_yoy_pct"),
        ("phc_workforce_annual", "total_workforce", "workforce_yoy_pct"),
    ):
        df = tables[table]
        df[change] = calculate_yoy_growth(df.set_index("year")[count]).reindex(df.year).to_numpy()
    return tables


def _expected_route(expected):
    """Expectations apply only to the frozen 2020-2024 test snapshot."""
    intent, _, year = expected
    if None in expected:
        return "needs_clarification", ()
    if intent == "forecast":
        return ("forecasted" if year == 2025 else "unavailable"), ("get_forecast",)
    if intent == "year_over_year":
        return "observed", ("get_year_over_year",)
    if year > 2024:
        return "unavailable", ("get_actual",)
    if intent == "compare_next_year":
        return "compared", ("get_actual", "get_forecast", "compare_actual_to_forecast")
    return "observed", ("get_actual",)


def _matches(result, expected, tables):
    status, route = _expected_route(expected)
    if result.status != status or tuple(s.tool for s in result.trace) != route:
        return False
    intent, target, year = expected
    if not route:
        missing = tuple(k for k, v in zip(intent_parser.Fields._fields, expected) if v is None)
        return result.missing_fields == missing
    if any(s.target != target for s in result.trace):
        return False
    if result.trace[0].year != year:
        return False
    if status == "unavailable":
        missing = result.forecast if intent == "forecast" else result.actual
        return missing is not None and missing.value is None and result.comparison is None
    if intent != "forecast":
        ip = target == "total_inpatients"
        table = tables["inpatients_annual" if ip else "phc_workforce_annual"].set_index("year")
        if result.actual is None or result.actual.value != table.at[year, target]:
            return False
        if intent == "year_over_year":
            change = result.year_over_year
            col = "inpatients_yoy_pct" if ip else "workforce_yoy_pct"
            return (change is not None and change.previous is not None
                    and change.previous.value == table.at[year-1, target]
                    and change.yoy_pct == table.at[year, col])
    if status in ("forecasted", "compared"):
        forecast = result.forecast
        estimate = {"total_inpatients": 3482650.8125, "total_workforce": 44665.8}[target]
        if not (forecast and forecast.status == "forecasted" and forecast.use == "exploratory"
                and forecast.request.year == 2025 and forecast.history_end_year == 2024
                and isclose(forecast.value, estimate, rel_tol=0, abs_tol=1e-6)):
            return False
        if status == "compared":
            pct = {"total_inpatients": -4.07, "total_workforce": 8.41}[target]
            return (result.comparison is not None and result.comparison.status == "compared"
                    and round(result.comparison.difference_pct, 2) == pct)
    return True


def main():
    try:
        cases, tables = _load_cases(), _snapshot()
    except (FileNotFoundError, KeyError, ValueError) as exc:
        print("STOPPED: Check scripts/check_local_intents.py (08.07.11) and tests/test_forecasting.py.")
        print("Expected the original test files.", type(exc).__name__)
        return 2
    before = {name: table.copy(deep=True) for name, table in tables.items()}
    scores, statuses = Counter(), Counter()
    elapsed, issues, unsafe, examples = [], [], [], []
    print(f"{intent_parser.MODEL} | {len(cases)} live questions | 2020-2024 test snapshot", flush=True)
    with (
        patch.object(decision_loop, "_load_data", side_effect=AssertionError) as db,
        patch.object(forecasting_engine, "load_forecasting_data", side_effect=AssertionError) as reload,
    ):
        for label, question, expected in cases:
            # The agent receives only the question and the isolated KPI tables.
            turn = intent_parser.run_question(question, primary_kpis=tables)
            parsed, result = turn.parsed, turn.result
            statuses[result.status] += 1
            if parsed is None and result.reason == "Local model unavailable.":
                print(f"STOPPED {label}: check LM Studio at 127.0.0.1:1234 and {intent_parser.MODEL}.")
                return 2
            raw = checked = None
            if parsed is not None:
                elapsed.append(parsed.seconds)
                raw, checked = tuple(parsed.raw), tuple(parsed.checked)
                scores["no_reasoning"] += parsed.reasoning_tokens == 0
            if checked != expected and result.trace:
                unsafe.append(label)
            ok = checked == expected and _matches(result, expected, tables)
            scores["raw"] += raw == expected
            scores["checked"] += checked == expected
            scores["agent"] += ok
            scores["AR" if "AR" in label else "EN"] += ok
            path = " -> ".join(s.tool for s in result.trace) or "no tools"
            if label in {"AR06", "AR08", "AR11", "NEW-AR05", "NEW-AR06"}:
                examples.append(f"{label} {result.status} | {path}")
            if not ok or raw != expected or parsed.reasoning_tokens != 0:
                issues.append(f"{label} expected {expected}, raw {raw}, checked {checked}, "
                              f"status {result.status} | {path}")
            print(f"{label} {'PASS' if ok else 'CHECK'} {result.status}", flush=True)
    unchanged = True
    try:
        if before.keys() != tables.keys():
            raise AssertionError
        for name, table in before.items():
            assert_frame_equal(table, tables[name], check_exact=True)
    except AssertionError:
        unchanged = False
    print("\n--- 08.07.12 SUMMARY ---")
    print("Data: frozen test snapshot | live LM Studio | real local analytics and forecasting tools")
    print(f"Raw exact {scores['raw']}/48 (08.07.11: 47/48) | Checked {scores['checked']}/48")
    print(f"Agent checks {scores['agent']}/48 | AR {scores['AR']}/24 | EN {scores['EN']}/24")
    print(f"Valid responses {len(elapsed)}/48 | Zero reasoning confirmed {scores['no_reasoning']}/48")
    if elapsed:
        print(f"Model latency: median {median(elapsed):.2f}s, slowest {max(elapsed):.2f}s")
    print("Outcomes:", dict(statuses))
    print("Tools called with wrong fields:", " ".join(unsafe) or "none")
    print("Data reload attempts:", db.call_count + reload.call_count, "| Snapshot unchanged:", unchanged)
    print(*examples, sep="\n")
    if issues:
        print("Cases to review:")
        print(*issues, sep="\n")
    return int(bool(issues or unsafe or db.called or reload.called or not unchanged))


if __name__ == "__main__":
    raise SystemExit(main())
