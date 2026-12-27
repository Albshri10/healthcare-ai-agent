"""Read-only smoke check of the chat handler with local LM Studio and SQL."""

import json
from pathlib import Path
import sys

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.evidence import TurnTables
from app.main import Message, chat


def ask(question):
    print(f"\n> {question}", flush=True)
    response = chat(Message(question=question))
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
    raise SystemExit(main())
