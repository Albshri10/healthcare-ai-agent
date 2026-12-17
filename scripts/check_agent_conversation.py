"""Test bounded follow-ups, or start one local terminal chat with --chat.

The default demonstration uses the 2020-2024 reference data, LM Studio and
PostgreSQL. Use --wording for dialect and typo checks or --offline for unit tests.
"""

import argparse
from pathlib import Path
import runpy
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))

from src.agent import intent_parser
from src.agent.conversation import AgentSession


def chat():
    session = AgentSession()
    print("Local chat | /reset clears the pending question | /quit exits")
    while True:
        try:
            question = input("\n> ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return 0
        if question.casefold() == "/quit":
            return 0
        if question.casefold() == "/reset":
            session.reset()
            print("Session reset.")
        elif question:
            print(session.ask(question).text)


def offline_tests():
    suite = unittest.TestSuite()
    for name in ("test_answer_builder.py", "test_conversation.py"):
        suite.addTests(unittest.TestLoader().discover(str(ROOT / "tests"), pattern=name))
    result = unittest.TextTestRunner(stream=sys.stdout).run(suite)
    return result.testsRun > 0 and result.wasSuccessful() and not result.skipped


def cases():
    bank = runpy.run_path(str(ROOT / "scripts" / "check_local_intents.py"))
    for kind, pair, replies in (
        ("year", bank["PAIRS"][9], ("٢٠٢٤", "2024")),
        ("target", bank["SCOPE_PAIRS"][1], ("نعم", "Yes")),
    ):
        for lang, question, reply in zip(("ar", "en"), pair[3:], replies):
            yield kind, lang, question, reply, pair[:3]


def verify_reply(kind, lang, answer):
    r = answer.turn.result
    if answer.language != lang or answer.turn.parsed is not None:
        return False
    if kind == "year":
        return (
            r.status == "observed" and r.actual is not None
            and r.actual.request.target == "total_inpatients" and r.actual.request.year == 2024
            and r.actual.value == 3630334 and "3,630,334" in answer.text
            and "inpatients_total.csv" in answer.text
            and ("المنوّمين" if lang == "ar" else "inpatients") in answer.text
            and tuple(step.tool for step in r.trace) == ("get_actual",)
        )
    return (
        r.status == "unavailable" and r.forecast is not None
        and r.forecast.request.target == "total_workforce" and r.forecast.request.year == 2029
        and r.forecast.history_end_year == 2024 and r.forecast.value is None
        and all(year in answer.text for year in ("2029", "2024", "2025"))
        and ("لا يتوفر تقدير" if lang == "ar" else "No forecast") in answer.text
        and "44,666" not in answer.text
        and tuple(step.tool for step in r.trace) == ("get_forecast",)
    )


def live_checks():
    from src.analytics import queries

    passed = calls = loads = extra = 0
    for kind, lang, question, reply, expected in cases():
        session = AgentSession()
        print(f"\n[{lang.upper()} {kind}] {question}", flush=True)
        with (
            patch.object(intent_parser, "_ask", wraps=intent_parser._ask) as model,
            patch.object(queries, "load_primary_data", wraps=queries.load_primary_data) as db,
        ):
            first = session.ask(question)
            print(first.text, flush=True)
            if first.turn.result.status == "error":
                print("STOPPED: first question failed.")
                return 2
            ready = (
                first.language == lang and first.turn.parsed is not None
                and first.turn.parsed.checked == expected
                and first.turn.result.status == "needs_clarification"
                and first.turn.result.missing_fields == (kind,) and not first.turn.result.trace
                and model.call_count == 1 and db.call_count == 0
            )
            if kind == "target":
                ready = ready and ("وزارة الصحة" if lang == "ar" else "Ministry of Health") in first.text
            if not ready:
                print("REVIEW: expected a clarification before any data load.")
                loads += db.call_count
                calls += model.call_count
                continue
            print(f"> {reply}")
            answer = session.ask(reply)
            print(answer.text, flush=True)
            if answer.turn.result.status == "error":
                print("STOPPED: follow-up failed.")
                return 2
            calls += model.call_count
            loads += db.call_count
            extra += model.call_count - 1
            if model.call_count == db.call_count == 1 and verify_reply(kind, lang, answer):
                passed += 1
            else:
                print("REVIEW: check the follow-up result or call counts.")
    print("\n--- 08.09.01 SUMMARY ---")
    print(f"Conversations {passed}/4 | Model calls {calls} | Primary data loads {loads}")
    print(f"Extra model calls for short replies: {extra}")
    ok = passed == calls == loads == 4 and extra == 0
    print("Follow-up checks:", "PASSED" if ok else "REVIEW")
    return 0 if ok else 1


def wording_checks():
    """Exercise the local model and the 2024 reference count on new phrasing."""
    from src.analytics import queries

    cases = (
        ("AR-control", "وش كان اجمالي الموظفين بمراكز الرعايه الصحيه الاوليه التابعه لوزارة الصحه سنه ٢٠٢٤؟", "count"),
        ("AR-typo", "وش كان اجمالي الموظفين بمراكز الرعايه الصحيه الاوليه التابعه لوزراة الصحه سنه ٢٠٢٤؟", "count"),
        ("AR-dialect", "كم واحد كان يشتغل بمراكز الرعاية الصحية الأولية التابعة لوزارة الصحة سنة 2024؟", "count"),
        ("EN-wording", "How many people worked at Ministry of Health primary care centers in 2024?", "count"),
        ("AR-unclear", "كم واحد كان يشتغل بمراكز الرعاية الصحية الأولية سنة 2024؟", "confirm"),
        ("AR-private", "كم واحد كان يشتغل بمراكز الرعاية الصحية الأولية الخاصة سنة 2024؟", "outside"),
        ("AR-negated", "كم واحد كان يشتغل بمراكز الرعاية الأولية غير التابعة لوزارة الصحة سنة 2024؟", "outside"),
    )
    passed = calls = loads = 0
    target = "total_workforce"
    for label, question, expected in cases:
        print(f"\n[{label}] {question}", flush=True)
        with (
            patch.object(intent_parser, "_ask", wraps=intent_parser._ask) as model,
            patch.object(queries, "load_primary_data", wraps=queries.load_primary_data) as db,
        ):
            answer = AgentSession().ask(question)
        calls += model.call_count
        loads += db.call_count
        parsed, result = answer.turn.parsed, answer.turn.result
        print(answer.text, flush=True)
        if result.status == "error" or parsed is None:
            print("STOPPED: could not complete this question.")
            return 2
        ok = model.call_count == 1 and answer.language == label[:2].lower()
        if expected == "count":
            ok = (
                ok and parsed.checked == ("actual", target, 2024)
                and result.status == "observed" and db.call_count == 1
                and tuple(step.tool for step in result.trace) == ("get_actual",)
                and result.actual is not None and result.actual.request.target == target
                and result.actual.request.year == 2024 and result.actual.value == 41199
                and "41,199" in answer.text and "workforce_detail.csv" in answer.text
            )
        else:
            ok = (
                ok and parsed.checked.target is None and parsed.checked.year == 2024
                and result.status == "needs_clarification" and not result.trace
                and db.call_count == 0 and "41,199" not in answer.text
            )
            if expected == "confirm":
                ok = (ok and result.missing_fields == ("target",) and "وزارة الصحة" in answer.text
                      and "2024" in answer.text and "المنوّمين" not in answer.text)
            else:
                ok = ok and "خارج نطاق" in answer.text and "المنوّمين" not in answer.text
        print(f"{'PASS' if ok else 'REVIEW'} | model {tuple(parsed.raw)} | "
              f"checked {tuple(parsed.checked)} | loads {db.call_count}")
        passed += int(ok)
    print("\n--- 08.09.06 SUMMARY ---")
    print(f"Questions {passed}/{len(cases)} | Model calls {calls} | Primary data loads {loads}")
    ok = passed == calls == len(cases) and loads == 4
    print("Wording checks:", "PASSED" if ok else "REVIEW")
    return 0 if ok else 1


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    mode = cli.add_mutually_exclusive_group()
    mode.add_argument("--offline", action="store_true")
    mode.add_argument("--chat", action="store_true")
    mode.add_argument("--wording", action="store_true")
    args = cli.parse_args()
    if args.chat:
        return chat()
    if not offline_tests():
        return 1
    if args.offline:
        return 0
    return wording_checks() if args.wording else live_checks()


if __name__ == "__main__":
    raise SystemExit(main())
