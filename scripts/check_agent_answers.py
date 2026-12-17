"""08.08.02: check both languages against each live turn, without a second model call.

Run from the project root with python -I -B scripts/check_agent_answers.py.
Use --offline to run only the rendering tests or --question "..." for one
live question. The demonstration uses the phase 08.07.13 reference release.
"""
import argparse
from pathlib import Path
import re
import runpy
import sys
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from src.agent.answer_builder import answer_question, format_answer
from src.agent import intent_parser


def offline_tests():
    suite = unittest.defaultTestLoader.discover(
        str(ROOT / "tests"), pattern="test_answer_builder.py"
    )
    result = unittest.TextTestRunner(stream=sys.stdout).run(suite)
    return result.testsRun > 0 and result.wasSuccessful() and not result.skipped


def verify_text(text, language, turn):
    """Check the displayed values and their roles for the 08.07 reference cases."""
    def require(condition, reason):
        if not condition:
            raise ValueError(f"{language.upper()} text: {reason}")

    def numbers(line):
        return re.findall(r"[+-]?\d+(?:,\d{3})*(?:\.\d+)?%?", line)

    ar = language == "ar"
    r = turn.result
    a, f = r.actual, r.forecast
    year = str(turn.parsed.checked.year)
    lines = text.splitlines()
    require(bool(text.strip()), "Empty answer.")
    if r.status == "needs_clarification":
        require(numbers(text) == [year] and ".csv" not in text, "Expected only the retained year.")
        require(("وزارة الصحة" if ar else "Ministry of Health") in text
                and text.endswith("؟" if ar else "?"), "Expected a scope question.")
        return
    if r.status == "unavailable":
        require(numbers(text) == [year, str(a.history_end_year)], "Expected only the two years.")
        require(("لا تتوفر بيانات فعلية" if ar else "No observed value") in text,
                "Missing actual was not explained.")
        return

    row = f or a
    source = row.evidence.source_files[0]
    require(text.count(source) == 1 and lines[-1].endswith(source), "Wrong or repeated source.")
    if row.request.target == "total_inpatients":
        scope = "بجميع القطاعات الصحية" if ar else "all health sectors"
    else:
        scope = "التابعة لوزارة الصحة" if ar else "Ministry of Health primary care centers"
    require(scope in text, "Missing population scope.")
    if r.status == "observed":
        change = r.year_over_year
        prev = change.previous
        rate = f"{abs(change.yoy_pct):.2f}%"
        counts = [f"{prev.value:,}", f"{a.value:,}"]
        start = str(prev.request.year)
        expected = ([rate, counts[0], start, counts[1], year] if ar
                    else [start, year, rate, *counts])
        require(numbers(text) == expected, "Check year-over-year values and years.")
        verb = ("ارتفع", "rose") if change.yoy_pct > 0 else ("انخفض", "fell")
        require(verb[0 if ar else 1] in lines[0], "Wrong annual direction.")
        return

    end = str(f.history_end_year)
    future, estimate = str(f.request.year), f"{f.value:,.0f}"
    require(("الاستكشافي" if ar else "exploratory") in lines[0], "Missing exploratory label.")
    require(len(lines) >= 3 and end in numbers(lines[-2]), "Missing data cutoff.")
    require(("لم تُختبر دقة النموذج" if ar else "has not been independently verified") in lines[-2],
            "Missing forecast limitation.")
    if r.status == "forecasted":
        require(numbers(lines[0]) == [future, estimate], "Wrong forecast value or year.")
        return
    c = r.comparison
    delta, rate = f"{abs(c.difference):,.0f}", f"{abs(c.difference_pct):.2f}%"
    direction = ("أعلى", "above") if c.difference > 0 else ("أقل", "below")
    require(direction[0 if ar else 1] in lines[0], "Wrong comparison direction.")
    expected = [future, year, delta, rate] if ar else [future, delta, rate, year]
    require(numbers(lines[0]) == expected, "Check the difference, percentage and years.")
    require(numbers(lines[1]) == [f"{a.value:,}", year, estimate, future],
            "Check which count belongs to each year.")


def preview():
    from src.analytics import queries

    try:
        reference = runpy.run_path(str(ROOT / "scripts" / "check_live_agent.py"))
        questions = {lab: (q, expected, status)
                     for lab, q, expected, status in reference["questions"]()}
    except (KeyError, FileNotFoundError, IndexError):
        print("STOPPED: missing question bank or live checks from 08.07.")
        return 2

    labels = ("AR08", "EN08", "EN09", "AR04", "AR02", "EN06", "SCOPE-AR02")
    failures = []
    checked = {"ar": 0, "en": 0}
    calls = loads = 0
    for label in labels:
        question, expected, status = questions[label]
        print(f"\n[{label}] {question}", flush=True)
        # Both wrappers delegate to the live functions and count their calls.
        with (
            patch.object(intent_parser, "_ask", wraps=intent_parser._ask) as model,
            patch.object(queries, "load_primary_data", wraps=queries.load_primary_data) as db,
        ):
            answer = answer_question(question)
            other = "en" if answer.language == "ar" else "ar"
            alternate = format_answer(question, answer.turn, language=other)
        calls += model.call_count
        loads += db.call_count
        print(answer.text, flush=True)
        if answer.turn.result.status == "error":
            print(f"STOPPED at {label}. Run incomplete.")
            return 2
        try:
            reference["verify"](answer.turn, expected, status, db.call_count)
            if model.call_count != 1:
                raise ValueError("Expected a single local model call.")
            if answer.language != ("ar" if "AR" in label else "en"):
                raise ValueError("Wrong answer language.")
        except ValueError as exc:
            failures.append(f"REVIEW {label}: {exc}")
            continue
        issues = []
        for language, text in ((answer.language, answer.text), (other, alternate)):
            try:
                verify_text(text, language, answer.turn)
            except ValueError as exc:
                issues.append(str(exc))
            else:
                checked[language] += 1
        if issues:
            failures.append(f"REVIEW {label}: " + " | ".join(issues))

    print("\n--- 08.08.02 SUMMARY ---")
    print(f"Live answer checks {len(labels) - len(failures)}/{len(labels)}")
    print(f"Rendered answers {sum(checked.values())}/{2 * len(labels)} | "
          f"AR {checked['ar']}/{len(labels)} | EN {checked['en']}/{len(labels)}")
    print(f"Model calls {calls} | Primary data loads {loads}")
    for failure in failures:
        print(failure)
    ok = not failures and calls == len(labels) and loads == len(labels) - 1
    print("Bilingual answer checks:", "PASSED" if ok else "REVIEW")
    return 0 if ok else 1


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true")
    mode.add_argument("--question", type=str)
    args = cli.parse_args()
    if args.question is not None:
        reply = answer_question(args.question)
        print(reply.text)
        return 2 if reply.turn.result.status == "error" else 0
    if not offline_tests():
        return 1
    return 0 if args.offline else preview()


if __name__ == "__main__":
    raise SystemExit(main())
