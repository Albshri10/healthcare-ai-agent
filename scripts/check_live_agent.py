"""08.07.13.2: exercise LM Studio and the live PostgreSQL read path.

Run from the project root with python -I -B scripts/check_live_agent.py.
The reference values are regression checks for the 2020-2024 release only.
They are never passed to the model or to the analytics or forecast tools.
"""
from math import isclose
from pathlib import Path
import runpy
import sys
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from src.agent.intent_parser import MODEL, run_question
from src.analytics import queries


# Use the same prompts as the earlier evaluation. Only the question goes to Qwen.
ROUTES = {
    "needs_clarification": (),
    "unavailable": ("get_actual",),
    "observed": ("get_year_over_year",),
    "forecasted": ("get_forecast",),
    "compared": ("get_actual", "get_forecast", "compare_actual_to_forecast"),
}
REFERENCE = {
    "total_inpatients": (3630334, 3482650.8125, -4.07, "inpatients_total.csv"),
    "total_workforce": (41199, 44665.8, 8.41, "workforce_detail.csv"),
}


def questions():
    bank = runpy.run_path(str(ROOT / "scripts" / "check_local_intents.py"))
    for group, number, status in (
        ("SCOPE_PAIRS", 2, "needs_clarification"),
        ("PAIRS", 8, "compared"),
        ("PAIRS", 9, "compared"),
        ("PAIRS", 4, "observed"),
        ("PAIRS", 2, "unavailable"),
        ("PAIRS", 6, "forecasted"),
    ):
        intent, target, year, ar, en = bank[group][number - 1]
        prefix = "SCOPE-" if group == "SCOPE_PAIRS" else ""
        for language, text in (("AR", ar), ("EN", en)):
            yield f"{prefix}{language}{number:02d}", text, (intent, target, year), status


def verify(turn, expected, status, loads):
    def require(condition, reason):
        if not condition:
            raise ValueError(reason)

    p, r = turn.parsed, turn.result
    require(p is not None, r.reason or "No parsed question.")
    require(p.checked == expected, f"checked fields {p.checked}, expected {expected}")
    require(r.status == status, f"expected {status}, got {r.status}: {r.reason or ''}")
    require(tuple(s.tool for s in r.trace) == ROUTES[status], "Unexpected tool route.")
    require(loads == int(status != "needs_clarification"), "Unexpected primary load count.")
    require(p.reasoning_tokens == 0, "Zero reasoning tokens not confirmed.")
    if status == "needs_clarification":
        require(r.missing_fields == ("target",), "Clarification should preserve the year.")
        return "target requested, year retained"
    _, target, year = expected
    actual, estimate, pct, source = REFERENCE[target]
    require(all(s.target == target for s in r.trace) and r.trace[0].year == year,
            "Unexpected target or year.")
    if status == "unavailable":
        require(r.actual is not None and r.actual.value is None and r.forecast is None
                and r.comparison is None, "Missing actual was replaced.")
        return "no observed value, no forecast substituted"
    if status in ("observed", "compared"):
        a = r.actual
        require(a is not None and a.request.year == year and a.value == actual
                and a.evidence.source_files == (source,), "Check observed count and source.")
    if status == "observed":
        y = r.year_over_year
        require(y is not None and y.previous is not None and y.previous.value == 3831824
                and y.previous.request.year == year - 1 and y.yoy_pct is not None
                and round(y.yoy_pct, 2) == -5.26, "Unexpected annual change.")
        return f"{y.previous.value:,} to {r.actual.value:,} ({y.yoy_pct:+.2f}%)"
    f = r.forecast
    require(f is not None and f.status == "forecasted" and f.history_end_year == 2024
            and f.request.year == 2025 and f.use == "exploratory" and f.limitation
            and f.evidence.source_files == (source,) and f.value is not None
            and isclose(f.value, estimate, abs_tol=1e-6, rel_tol=0),
            "Check forecast, horizon, use or source.")
    detail = f"2025 exploratory {f.value:,.4f} | {source}"
    if status == "compared":
        c = r.comparison
        require(c is not None and c.difference_pct is not None
                and round(c.difference_pct, 2) == pct, "Unexpected comparison.")
        detail = f"2024 actual {r.actual.value:,} | {detail} | {c.difference_pct:+.2f}%"
    return detail


def main():
    try:
        cases = list(questions())
    except (FileNotFoundError, KeyError, IndexError, ValueError):
        print("STOPPED: expected scripts/check_local_intents.py from 08.07.11.")
        return 2
    print(f"{MODEL} | 12 local questions | live database | 2020-2024 reference", flush=True)
    passes = raw_hits = total_loads = 0
    issues, unsafe, corrections, details = [], [], [], {}
    for label, question, expected, status in cases:
        # wraps delegates to the real query function on each call. No test KPI data.
        with patch.object(queries, "load_primary_data", wraps=queries.load_primary_data) as read:
            turn = run_question(question)
        p, r = turn.parsed, turn.result
        total_loads += read.call_count
        raw_hits += int(p is not None and p.raw == expected)
        if p is not None and p.checked != p.raw:
            corrections.append(f"{label} raw {tuple(p.raw)} | checked {tuple(p.checked)}")
        if (p is None or p.checked != expected) and r.trace:
            unsafe.append(label)
        path = " -> ".join(s.tool for s in r.trace) or "no tools"
        print(f"{label} {r.status} | loads {read.call_count} | {path}", flush=True)
        if r.status == "error":
            print(f"STOPPED {label}: {r.reason or 'Request failed.'} Incomplete run.")
            return 2
        try:
            detail = verify(turn, expected, status, read.call_count)
        except ValueError as exc:
            issues.append(f"{label} {exc}")
        else:
            passes += 1
            details.setdefault(detail, []).append(label)

    print("\n--- 08.07.13.2 SUMMARY ---")
    print(f"Raw exact {raw_hits}/12 | Live agent checks {passes}/12")
    print(f"Primary data loads {total_loads} (expected 10) | Wrong-field calls: {unsafe or 'none'}")
    for detail, labels in details.items():
        print("/".join(labels), detail)
    for correction in corrections:
        print("SCOPE CHECK", correction)
    for issue in issues:
        print("REVIEW", issue)
    ok = passes == len(cases) == 12 and total_loads == 10 and not unsafe
    print("Live integration:", "PASSED" if ok else "REVIEW")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
