"""Read-only smoke check of the chat handler with local LM Studio and SQL."""

from decimal import Decimal, ROUND_HALF_UP
import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.evidence import TurnTables
from app.main import Message, chat


def ask(question, *, reference=None):
    print(f"\n> {question}", flush=True)
    response = chat(Message(question=question, reference=reference))
    answer = json.loads(response.body)
    print(answer.get("text") or answer.get("error", "Request failed."))
    source = "Qwen" if answer.get("generated") else "Application"
    if answer.get("model") and not answer.get("generated"):
        source += " (question interpreted by Qwen)"
    print("Status", answer.get("status", "error"), "| Reply by", source)
    return answer


def matches_card(answer, year, kind, value=None):
    report = answer.get("report") or {}
    if report.get("target") != "total_inpatients" or not report.get("points"):
        return False
    point = report["points"][-1]
    return (point["year"] == year and point["kind"] == kind and point["value"] is not None
            and (value is None or point["value"] == value))


def check_change():
    """Run the browser's three turns without requiring a running web server."""
    try:
        annual = TurnTables()["phc_workforce_annual"].set_index("year")
        year = int(annual.index.max())
        before = int(annual.at[year - 1, "total_workforce"])
        now = int(annual.at[year, "total_workforce"])
        if before == 0:
            raise ValueError("Zero baseline")
    except Exception:
        print("STOPPED | Check SQL and two consecutive workforce years with a nonzero baseline.")
        return 2
    card = ask(f"كيف تغيّر عدد العاملين بمراكز الرعاية الأولية التابعة لوزارة الصحة في {year} مقارنة بعام {year - 1}؟")
    report = card.get("report") or {}
    if (card.get("status") != "observed" or report.get("target") != "total_workforce"
            or not report.get("comparison") or not card.get("reference")):
        print("REVIEW | Expected an observed workforce comparison.")
        return 1

    label = ask("وش يعني العدد الفعلي", reference=card["reference"])
    if (label.get("topic") != "actual" or not label.get("reference")
            or label["reference"] == card["reference"]):
        print("REVIEW | Definition lost the previous observation.")
        return 1
    verb = "انخفض" if now < before else "ارتفع" if now > before else "ما تغير"
    why = ask(f"طيب ليه {verb} عدد العاملين؟ وش الأسباب المحتملة؟", reference=label["reference"])
    text = why.get("text", "")
    expected = [str(year - 1), str(year), f"{before:,}", f"{now:,}"]
    if now != before:
        expected.extend((f"{abs(now - before):,}", report.get("display_pct") or "missing",
                         "ما تثبت السبب", "للتحقق", "بمقدار"))
    ok = (why.get("status") == "explained_change" and not why.get("generated")
          and all(s in text for s in expected) and "لا يتوفر تفصيل" not in text)
    print("PASS" if ok else "REVIEW", "| Workforce follow-up matches SQL after a definition")
    return 0 if ok else 1


def check_review():
    """Check bilingual follow-ups against an independent read of three consecutive years."""
    tables = TurnTables()
    for staff in (True, False):
        target = "total_workforce" if staff else "total_inpatients"
        key = "phc_workforce_annual" if staff else "inpatients_annual"
        try:
            annual = tables[key].set_index("year")[target]
            year = int(annual.index.max())
            a, b, c = (int(annual.at[y]) for y in (year - 2, year - 1, year))
            if not a or not b:
                raise ValueError("Undefined percentage")
        except Exception:
            print("STOPPED | Check SQL, three consecutive observations and nonzero baselines for", target)
            return 2
        question = (f"كيف تغيّر عدد العاملين بمراكز الرعاية الأولية التابعة لوزارة الصحة في {year} مقارنة بعام {year-1}؟"
                    if staff else f"How did the number of inpatients in Saudi hospitals change from {year-1} to {year}?")
        card = ask(question)
        report = card.get("report") or {}
        points = report.get("points") or []
        if (card.get("status") != "observed" or report.get("target") != target or not card.get("reference")
                or not points or points[-1].get("kind") != "actual"
                or points[-1].get("year") != year or points[-1].get("value") != c):
            print("REVIEW | Expected an observed card for", target, year)
            return 1
        follow = "وش تنصح أراجع؟" if staff else "What should I review?"
        answer = ask(follow, reference=card["reference"])
        text = answer.get("text", "")
        expected = [str(year), str(year - 1), f"{b:,}", f"{c:,}"]
        if b != c:
            expected.append(str(year - 2))
            expected.append("ابدأ بمراجعة" if staff else "Start with")
            for start, end in ((a, b), (b, c)):
                if start != end:
                    rate = abs(end - start) / start * 100
                    expected.append("0.01%" if rate < 0.01 else f"{rate:.2f}%")
            if a != b:
                continued = (b - a) * (c - b) > 0
                expected.append(("تكرّر" if staff else "both annual comparisons") if continued
                                else ("انعكس" if staff else "direction reversed"))
        ok = (answer.get("status") == "reviewed_change" and not answer.get("generated")
              and not answer.get("model") and answer.get("reference") not in (None, card["reference"])
              and all(item in text for item in expected))
        print("PASS" if ok else "REVIEW", "| Observed pattern and counts", target, year)
        if not ok:
            return 1
    return 0


def check_what_if():
    """Check repeated scenarios independently against the latest observed row per series."""
    tables = TurnTables()
    for staff in (True, False):
        target = "total_workforce" if staff else "total_inpatients"
        key = "phc_workforce_annual" if staff else "inpatients_annual"
        try:
            counts = tables[key].set_index("year")[target]
            year = int(counts.index.max())
            base = int(counts.at[year])
        except Exception:
            print("STOPPED | Check SQL and the latest observation for", target)
            return 2
        question = (f"كم بلغ عدد العاملين في مراكز الرعاية الأولية التابعة لوزارة الصحة عام {year}؟"
                    if staff else f"How many inpatients were recorded across Saudi hospitals in {year}?")
        observed = ask(question)
        reference = observed.get("reference")
        report = observed.get("report") or {}
        points = report.get("points") or []
        if (observed.get("status") != "observed" or report.get("target") != target or not reference
                or not points or points[-1].get("year") != year or points[-1].get("kind") != "actual"
                or points[-1].get("value") != base):
            print("REVIEW | Expected an observed count matching SQL for", target, year)
            return 1
        cases = (("ماذا لو زاد العدد ٥٪؟", 500), ("طيب لو نقص ٢٫٥٪؟", -250)) if staff else (
            ("What if it decreased by 10%?", -1000), ("What if it increased by 5%?", 500)
        )
        for prompt, bp in cases:
            answer = ask(prompt, reference=reference)
            case = answer.get("scenario") or {}
            new_reference = answer.get("reference")
            exact = Decimal(base) * (1 + Decimal(bp) / 10000)
            value = int(exact.to_integral_value(rounding=ROUND_HALF_UP))
            ok = (answer.get("status") == "scenario" and answer.get("report") is None
                  and not answer.get("generated") and not answer.get("model")
                  and new_reference and new_reference != reference and case.get("target") == target
                  and case.get("year") == year and case.get("actual") == base and case.get("basis_points") == bp
                  and case.get("value") == value and case.get("difference") == value - base
                  and all(word in answer.get("text", "") for word in (str(year), f"{base:,}", f"{value:,}")))
            print("PASS" if ok else "REVIEW", "| Scenario against observed count", target, year, prompt)
            if not ok:
                return 1
            reference = new_reference
    return 0


def main():
    # An independent read supplies a reference value. The chat handler then
    # retrieves its own data. No counts or tables are passed to the model.
    try:
        annual = TurnTables()["inpatients_annual"]
        year = int(annual["year"].max())
        count = int(annual.loc[annual["year"] == year, "total_inpatients"].item())
    except Exception:
        print("STOPPED | Check the local database and the inpatient data.")
        return 2

    print(f"Latest inpatient observation | {year} | {count:,}")
    print("Review both descriptions for accuracy.")
    for question in ("What can you do?", "كيف تقدر تساعدني؟"):
        ask(question)

    following = year + 1
    current = ask(f"السلام عليكم، كم بلغ عدد المنومين الفعلي في مستشفيات المملكة عام {year}؟")
    missing = ask(f"What was the actual number of inpatients recorded across Saudi hospitals in {following}?")
    outlook = ask(f"Forecast the number of inpatients in Saudi hospitals for {following}.")

    checks = {
        "Observed count matches SQL": (
            current.get("status") == "observed" and f"{count:,}" in current.get("text", "")
            and matches_card(current, year, "actual", count)
        ),
        "Missing observation has no chart": (
            missing.get("status") == "unavailable" and missing.get("report") is None
            and "No observed value" in missing.get("text", "") and str(following) in missing["text"]
        ),
        "Forecast has a separate label": (
            outlook.get("status") == "forecasted"
            and matches_card(outlook, following, "forecast")
            and outlook["report"]["history_end_year"] == year
        ),
    }
    print()
    for name, ok in checks.items():
        print("PASS" if ok else "REVIEW", "|", name)
    return 0 if all(checks.values()) else 1


if __name__ == "__main__":
    if sys.argv[1:] == ["--what-if"]:
        raise SystemExit(check_what_if())
    if sys.argv[1:] == ["--review"]:
        raise SystemExit(check_review())
    raise SystemExit(check_change() if sys.argv[1:] == ["--change"] else main())
