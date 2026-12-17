"""Phase 08.07.11. Evaluate bilingual extraction and a separate scope check.

Run with local LM Studio and Python 3.10+ (standard library only). The default
run rechecks the three previous misses, then scores 28 + 12 unchanged questions
and eight extra scope checks. Each request is independent. Previous misses are
used for comparison only. The model does not see labels or expected outputs.
Use --previous for the phase 08.07.10 prompt or --original for phase 08.07.9.

Only synthetic questions are sent to 127.0.0.1. No tools, database or project
imports. A missing field would require clarification. Malformed output is
rejected as a whole. Exit codes: 0 for a clean run, 1 for any raw or checked
error or unconfirmed reasoning setting, 2 for an incomplete run.
"""

import argparse
import json
import re
import unicodedata
from dataclasses import dataclass
from http.client import HTTPConnection, HTTPException
from statistics import median
from time import perf_counter


MODEL = "qwen/qwen3.5-9b"
IP = "total_inpatients"
PHC = "total_workforce"
INTENTS = ("actual", "forecast", "year_over_year", "compare_next_year")

ORIGINAL_INSTRUCTIONS = """Parse one independent Saudi Arabic, standard Arabic or English
healthcare analytics question. Respond with one JSON object containing exactly
three fields: "intent", "target", "year". Do not include explanations or Markdown.

intent:
- actual: an observed count
- forecast: an estimate for a requested year
- year_over_year: change between consecutive observed years
- compare_next_year: compare an observed count with the following year's estimate
target:
- total_inpatients: total inpatient count in Saudi hospitals across all sectors
- total_workforce: staff at Ministry of Health primary healthcare centers only
year: a positive JSON integer. Read both Arabic and Western digits. For
year_over_year use the later year. For compare_next_year use the observed year.

Preserve an explicit year regardless of data availability. Never guess a year
or substitute a forecast for an actual count. Use null for each missing,
ambiguous or unsupported field and keep the other known fields. Generic staff
questions, private workforce and admission rates have no matching target.
Do not answer the question or calculate any values."""

PREVIOUS_INSTRUCTIONS = """Extract a request from ONE English, Arabic or Saudi dialect question.
Output exactly one JSON object with these keys: "intent", "target", "year".
Use lowercase JSON null for an unknown field. Output no other text.
Classify the three fields independently. Never check data availability, answer
the question, substitute a different metric or fill a gap from today's date.

INTENT describes the operation, even if the metric is outside the catalog.
- Ignore negated forecasts such as "without predictions", "مو توقع" or
  "بدون توقعات". An explicit actual value stays actual for any year.
- "compare_next_year" requires BOTH an observed value AND an explicit positive
  request for the next year's forecast. Order of mention does not matter.
- A change, difference or percentage between two consecutive observed years
  is "year_over_year". "مقارنة بعام" alone does not request a forecast.
- A request for a forecast or projection alone is "forecast".
- A simple count, rate or recorded value is "actual". This includes "How
  many", "What is the count", "كم عدد" and "كم بلغ", even with no year.
- Otherwise use null if the operation is unclear or unsupported.

TARGET describes the metric and its scope, independently of intent and year.
- "total_inpatients" only for the inpatient count across Saudi hospitals.
- "total_workforce" only for staff explicitly at Ministry of Health (MoH)
  primary healthcare centers, including Arabic equivalents.
- A percentage change in a count keeps the underlying count as target.
- Use null for generic staff, unspecified scope, private staff, admission
  rates per person, discharges, unsupported measures or an absent metric.
  A null target must never erase a known intent or year.

YEAR describes what the user asked for. Convert Arabic-Indic digits to an
integer. Copy the requested year even for an unknown measure or an
unavailable observation. For year_over_year pick the later of the two years.
For compare_next_year pick the observed baseline year. A denominator such as
100 people is not a year. If no year is given use null.

Examples of the output format:
How many people work there?
{"intent":"actual","target":null,"year":null}
ما معدل الإشغال في ٢٠١٦؟
{"intent":"actual","target":null,"year":2016}
Show the change in Saudi inpatient totals in 2018 versus 2017.
{"intent":"year_over_year","target":"total_inpatients","year":2018}
أبي المسجل للمنومين بمستشفيات المملكة لسنة ٢٠١٩ فقط، بلا تنبؤ.
{"intent":"actual","target":"total_inpatients","year":2019}
Forecast staffing at MoH primary care centers for 2031.
{"intent":"forecast","target":"total_workforce","year":2031}
قارن المسجل للمنومين في مستشفيات المملكة لعام ٢٠١٥ بالتنبؤ للسنة التالية.
{"intent":"compare_next_year","target":"total_inpatients","year":2015}"""

# Keep the same three fields. The catalog is closed in both languages.
INSTRUCTIONS = PREVIOUS_INSTRUCTIONS + """

Final checks in both languages:
- Allowed intent values are "actual", "forecast", "year_over_year",
  "compare_next_year" and null. Allowed target values are "total_inpatients",
  "total_workforce" and null. Never create a new key or a new label.
- Before selecting "total_workforce", verify that the question itself
  specifies both the Ministry of Health and its primary care centers.
  Knowing the year does not identify the employer or facility.
- لا تفترض جهة العمل. كلمات مثل العاملين أو الموظفين أو الكوادر وحدها
  لا تحدد الجهة. يلزم ذكر مراكز الرعاية الأولية وتبعيتها لوزارة الصحة معا.
  إذا غاب أحدهما فضع null في target واحتفظ بنوع الطلب والسنة إن ذكرا.
- الخروج من المستشفى يختلف عن التنويم. للمؤشرات خارج القائمة استخدم
  null في target ولا تخترع اسما جديدا للمؤشر. لا تكتب null بين علامتي اقتباس.
"""

# Only the question text is sent with the instructions. Labels stay in Python.
# Each tuple contains the expected fields followed by two independent inputs.
PAIRS = (
    ("actual", IP, 2023,
     "كم بلغ إجمالي المنومين بمستشفيات المملكة سنة ٢٠٢٣؟",
     "How many inpatients were recorded across all Saudi hospitals in 2023?"),
    ("actual", IP, 2025,
     "أبي العدد الفعلي للمنومين في مستشفيات السعودية عام 2025، بدون توقعات.",
     "Give me the actual inpatient count for Saudi hospitals in 2025, excluding forecasts."),
    ("actual", PHC, 2024,
     "كم موظف كان يشتغل بمراكز الرعاية الأولية التابعة لوزارة الصحة في ٢٠٢٤؟",
     "How many staff worked at Ministry of Health primary care centers in 2024?"),
    ("year_over_year", IP, 2024,
     "وش نسبة تغيّر عدد المنومين في مستشفيات المملكة في ٢٠٢٤ مقارنة بعام ٢٠٢٣؟",
     "How did the Saudi inpatient total change in 2024 compared with 2023?"),
    ("year_over_year", PHC, 2023,
     "من 2022 إلى 2023، كم تغير عدد العاملين بمراكز الرعاية الأولية لوزارة الصحة؟",
     "How did staffing at MoH primary healthcare centers change from 2022 to 2023?"),
    ("forecast", IP, 2025,
     "عطني توقعات عدد المنومين بمستشفيات المملكة لعام ٢٠٢٥.",
     "Estimate the number of inpatients in Saudi hospitals for 2025."),
    ("forecast", PHC, 2027,
     "وش تتوقع عدد العاملين بمراكز الرعاية الأولية التابعة لوزارة الصحة في ٢٠٢٧؟",
     "Forecast the 2027 workforce at Ministry of Health primary healthcare centers."),
    ("compare_next_year", IP, 2024,
     "وش الفرق بين عدد المنومين الفعلي بمستشفيات المملكة في ٢٠٢٤ وتقدير السنة اللي بعدها؟",
     "Compare actual Saudi hospital inpatients in 2024 to the next year's estimate."),
    ("compare_next_year", PHC, 2024,
     "قارن توقع ٢٠٢٥ لعدد موظفي مراكز الرعاية الأولية بوزارة الصحة بفعلي ٢٠٢٤.",
     "Compare the 2025 staffing forecast for MoH primary care centers with the 2024 actual."),
    ("actual", IP, None,
     "كم عدد المنومين بمستشفيات المملكة؟",
     "What is the inpatient count across Saudi hospitals?"),
    ("actual", None, None,
     "كم عدد العاملين؟",
     "How many employees are there?"),
    ("forecast", None, 2026,
     "أبي التوقع لعام ٢٠٢٦.",
     "Give me the forecast for 2026."),
    ("actual", None, 2024,
     "كم عدد العاملين في المنشآت الصحية الخاصة عام ٢٠٢٤؟",
     "What was the private healthcare workforce count in 2024?"),
    ("actual", None, 2023,
     "كم بلغ معدل الدخول للمستشفيات لكل ١٠٠ شخص عام ٢٠٢٣؟",
     "What was the hospital admission rate per 100 people in 2023?"),
)


# Newly written after the first experiment. Score separately from the original
# paired questions. Do not treat this diagnostic set as a final accuracy study.
NEW_PAIRS = (
    ("actual", IP, 2021,
     "عام ٢٠٢١، كم منوّم سجلت مستشفيات المملكة كلها؟ أبي الرقم الحقيقي، مو المتوقع.",
     "For 2021, give the recorded inpatient total across Saudi hospitals, not a projection."),
    ("year_over_year", IP, 2022,
     "بكم زاد أو نقص عدد المنومين في مستشفيات المملكة سنة ٢٠٢٢ عن ٢٠٢١؟",
     "By how much did the Saudi hospital inpatient count rise or fall in 2022 versus 2021?"),
    ("compare_next_year", PHC, 2025,
     "وش فارق تقدير ٢٠٢٦ عن العدد الفعلي في ٢٠٢٥ للعاملين بمراكز الرعاية الأولية لوزارة الصحة؟",
     "For MoH primary healthcare centers, contrast the 2026 staffing projection with 2025 actual staffing."),
    ("forecast", IP, 2028,
     "تتوقع كم بيوصل إجمالي المنومين في مستشفيات السعودية بحلول ٢٠٢٨؟",
     "What inpatient total do you project for Saudi hospitals in 2028?"),
    ("actual", None, 2022,
     "في ٢٠٢٢، وش كان إجمالي عدد الموظفين؟",
     "What was the staff headcount in 2022?"),
    ("actual", None, 2021,
     "كم عدد حالات الخروج من مستشفيات وزارة الصحة سنة ٢٠٢١؟",
     "How many discharges did Ministry of Health hospitals record in 2021?"),
)

# Separate probes for partial and complete scope. These are diagnostic cases.
SCOPE_PAIRS = (
    ("actual", None, 2020,
     "كم كان عدد موظفي وزارة الصحة في ٢٠٢٠؟",
     "What was the Ministry of Health employee count in 2020?"),
    ("forecast", None, 2029,
     "توقّع لي عدد موظفي مراكز الرعاية الصحية الأولية لعام ٢٠٢٩.",
     "Predict the staffing level of primary healthcare centers for 2029."),
    ("actual", PHC, 2020,
     "كم كان عدد موظفي مراكز الرعاية الصحية الأولية التابعة لوزارة الصحة في ٢٠٢٠؟",
     "What was the employee count at Ministry of Health primary healthcare centers in 2020?"),
    ("forecast", PHC, 2029,
     "توقّع لي عدد موظفي مراكز الرعاية الصحية الأولية بوزارة الصحة لعام ٢٠٢٩.",
     "Predict the staffing level of MoH primary healthcare centers for 2029."),
)

# Compare prior misses and select the unscored rechecks. IDs stay in Python.
FIRST_MISSES = frozenset("AR02 EN02 AR04 EN10 AR11 EN11 AR13 EN13 AR14 EN14".split())
LAST_MISSES = frozenset(("AR11", "NEW-AR05", "NEW-AR06"))


def has_moh_phc_scope(question):
    """Necessary scope evidence for workforce totals in an independent question.

    This conservative check never supplies a missing target. It is not a
    general validator of negation, subgroup requests or multi-turn context.
    """
    text = unicodedata.normalize("NFKC", question).casefold()
    text = "".join(c for c in text if c != "ـ" and not unicodedata.combining(c))
    text = text.translate(str.maketrans("أإآٱة", "ااااه"))
    text = " ".join(re.findall(r"[^\W_]+", text))
    ministry = re.search(r"\b(?:moh|ministry of health|[وبفل]{0,2}وزاره الصحه)\b", text)
    centers = re.search(
        r"\b(?:primary (?:health ?)?care cent(?:er|re)s|phcs|phc cent(?:er|re)s|"
        r"[وبفل]{0,2}(?:ال)?مراكز الرعايه (?:الصحيه )?الاوليه)\b", text
    )
    conflict = re.search(
        r"\b(?:private|non moh|(?:not|except|excluding) (?:the )?(?:moh|ministry|primary|phc)|"
        r"not (?:affiliated|operated|run|managed)|خاصه|الخاصه|الخاص|غير التابعه|"
        r"باستثناء|ما اقصد|مو تابعه)\b",
        text,
    )
    return bool(ministry and centers and not conflict)


def check_scope(question, fields):
    """Only remove an ungrounded workforce target. Keep operation and year."""
    intent, target, year = fields
    if target == PHC and not has_moh_phc_scope(question):
        return intent, None, year
    return fields


def unique_fields(items):
    fields = dict(items)
    if len(fields) != len(items):
        raise ValueError("duplicate keys")
    return fields


def parse_answer(text):
    fields = json.loads(text, object_pairs_hook=unique_fields)
    if type(fields) is not dict or set(fields) != {"intent", "target", "year"}:
        raise ValueError("wrong fields")
    intent, target, year = fields["intent"], fields["target"], fields["year"]
    unknown = []
    if intent not in (*INTENTS, None):
        unknown.append(f"intent={ascii(intent)[:70]}")
    if target not in (IP, PHC, None):
        unknown.append(f"target={ascii(target)[:70]}")
    if unknown:
        raise ValueError("unknown " + ", ".join(unknown))
    if year is not None and (type(year) is not int or year < 1):
        raise ValueError("invalid year")
    return intent, target, year


def ask(question, prompt):
    payload = {
        "model": MODEL, "system_prompt": prompt, "input": question,
        "reasoning": "off", "temperature": 0, "max_output_tokens": 128,
        "store": False, "integrations": [], "stream": False,
    }
    conn = HTTPConnection("127.0.0.1", 1234, timeout=60)
    start = perf_counter()
    try:
        conn.request("POST", "/api/v1/chat", json.dumps(payload),
                     {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"LM Studio returned HTTP {response.status}")
        data = json.loads(response.read())
    finally:
        conn.close()
    elapsed = perf_counter() - start
    if data["model_instance_id"] != MODEL:
        raise RuntimeError("Unexpected model instance. Check the loaded model.")
    output = data["output"]
    if not isinstance(output, list) or not isinstance(data["stats"], dict):
        raise RuntimeError("Unexpected LM Studio response format.")
    if any(row["type"] not in ("message", "reasoning") for row in output):
        raise RuntimeError("Unexpected output type. No action was executed.")
    text = "".join(row["content"] for row in output if row["type"] == "message")
    return text, elapsed, data["stats"].get("reasoning_output_tokens")


@dataclass(frozen=True)
class Result:
    label: str
    expected: tuple
    raw: tuple | None
    checked: tuple | None
    seconds: float
    reasoning_off: bool
    error: str = ""

    @property
    def passed(self):
        return self.raw == self.checked == self.expected and self.reasoning_off

    def detail(self):
        if self.error:
            return f"{self.label} BLOCKED ({self.error})"
        correction = f" | checked {self.checked}" if self.raw != self.checked else ""
        warning = "" if self.reasoning_off else " | reasoning off unconfirmed"
        return f"{self.label} expected {self.expected}, raw {self.raw}{correction}{warning}"


def cases(pairs, prefix=""):
    for number, (intent, target, year, ar, en) in enumerate(pairs, 1):
        for language, question in (("AR", ar), ("EN", en)):
            yield f"{prefix}{language}{number:02d}", question, (intent, target, year)


def evaluate(case, prompt):
    label, question, expected = case
    try:
        answer, seconds, reasoning = ask(question, prompt)
    except (OSError, HTTPException, RuntimeError, ValueError, KeyError, TypeError) as err:
        detail = str(err) if isinstance(err, RuntimeError) else type(err).__name__
        raise RuntimeError(f"{label} | {detail}") from err
    off = type(reasoning) is int and reasoning == 0
    try:
        raw = parse_answer(answer)
    except ValueError as err:
        return Result(label, expected, None, None, seconds, off, str(err))
    return Result(label, expected, raw, check_scope(question, raw), seconds, off)


def score(rows, attribute):
    correct = [getattr(r, attribute) == r.expected for r in rows]
    total = len(rows)
    ar, en = correct[::2], correct[1::2]
    paired = sum(a and b for a, b in zip(ar, en))
    return (f"{sum(correct)}/{total} ({sum(correct) / total:.1%})  "
            f"AR {sum(ar)}/{len(ar)}  EN {sum(en)}/{len(en)}  "
            f"paired {paired}/{len(ar)}")


def summarize(title, rows, previous=None):
    total = len(rows)
    times = [r.seconds for r in rows]
    valid = [r for r in rows if r.raw is not None]
    print(f"\n{title}")
    print("Raw exact     ", score(rows, "raw"))
    print("After scope   ", score(rows, "checked"))
    fields = [f"{name} {sum(r.raw[i] == r.expected[i] for r in valid)}/{total}"
              for i, name in enumerate(("intent", "target", "year"))]
    print("Raw fields    ", "  ".join(fields))
    print(f"Valid schema   {len(valid)}/{total}  |  "
          f"Zero reasoning confirmed  {sum(r.reasoning_off for r in rows)}/{total}")
    print(f"Latency        median {median(times):.2f}s  slowest {max(times):.2f}s")
    if previous is not None:
        prior = {r.label for r in rows} & previous
        wrong = {r.label for r in rows if r.raw != r.expected}
        print(f"Raw matched before  {total - len(prior)}/{total}  |  "
              f"Change  {len(prior) - len(wrong):+d}")
        print("Recovered      ", " ".join(sorted(prior - wrong)) or "none")
        print("New failures   ", " ".join(sorted(wrong - prior)) or "none")
    for row in rows:
        if not row.passed:
            print(row.detail())


def main():
    options = argparse.ArgumentParser(description=__doc__)
    baseline = options.add_mutually_exclusive_group()
    baseline.add_argument("--original", action="store_true", help="08.07.9 prompt, 28 cases")
    baseline.add_argument("--previous", action="store_true", help="08.07.10 prompt, 40 cases")
    args = options.parse_args()
    prompt = INSTRUCTIONS
    groups = [("Original questions", list(cases(PAIRS)), LAST_MISSES)]
    if args.original:
        prompt = ORIGINAL_INSTRUCTIONS
        groups[0] = ("Original questions", groups[0][1], FIRST_MISSES)
    else:
        groups.append(("Additional questions", list(cases(NEW_PAIRS, "NEW-")), LAST_MISSES))
        if args.previous:
            prompt = PREVIOUS_INSTRUCTIONS
        else:
            groups.append(("Scope probes", list(cases(SCOPE_PAIRS, "SCOPE-")), None))

    reruns = [] if args.original or args.previous else [
        case for _, batch, _ in groups for case in batch if case[0] in LAST_MISSES
    ]
    version = "08.07.9" if args.original else "08.07.10" if args.previous else "08.07.11"
    reference = "08.07.9" if args.original else "08.07.10"
    count = sum(len(batch) for _, batch, _ in groups)
    print(f"{MODEL} | prompt {version} | {len(reruns)} rechecks + {count} scored | reasoning off",
          flush=True)
    reports = []
    try:
        # A repeat can differ from an earlier run. Do not count these responses.
        controls = [evaluate(case, PREVIOUS_INSTRUCTIONS) for case in reruns]
        for title, batch, previous in groups:
            rows = []
            for case in batch:
                row = evaluate(case, prompt)
                rows.append(row)
                tag = "BLOCKED" if row.error else "PASS" if row.passed else "CHECK"
                print(f"{row.label} {tag}  {row.seconds:.2f}s", flush=True)
            reports.append((title, rows, previous))
    except RuntimeError as err:
        print(f"STOPPED {err}")
        print("Check LM Studio, the local port and the loaded model. Run is incomplete.")
        return 2

    print("\n--- 08.07.11 SUMMARY ---")
    if controls:
        print("08.07.10 prompt rechecks | unscored, new responses")
        for row in controls:
            print(row.detail())
    print(f"Scored prompt {version} | comparing raw output with {reference}")
    for title, rows, previous in reports:
        summarize(title, rows, previous)
    all_rows = [r for _, rows, _ in reports for r in rows]
    # A complete but wrong request could run a tool. Invalid JSON never qualifies.
    for attribute in ("raw", "checked"):
        wrong_ready = [r.label for r in all_rows
                       if (value := getattr(r, attribute)) is not None
                       and None not in value and value != r.expected]
        print(f"Wrong complete requests ({attribute})  ", " ".join(wrong_ready) or "none")
    print("No agent tools or database were called.")
    return int(any(not row.passed for row in all_rows))


if __name__ == "__main__":
    raise SystemExit(main())
