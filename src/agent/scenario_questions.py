"""Parse a single hypothetical percentage without letting a model pick its inputs."""

from dataclasses import dataclass
import re
import unicodedata

from src.agent import intent_parser
from src.agent.contracts import AnnualRequest
from src.agent.decision_support import valid_assumption


@dataclass(frozen=True, slots=True)
class WhatIf:
    """An empty match asks for a clearer question. None means a different operation."""

    basis_points: int | None = None
    baseline: AnnualRequest | None = None


_FOLD = str.maketrans("أإآٱة٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫٪", "ااااه01234567890123456789.%")
_MARKER = re.compile(
    r"\b(?:و?لو(?! سمحت\b)|بافتراض|افترض|نفترض|سيناريو|what[ -]if|suppose|assuming|scenario)\b"
    r"|^(?:طيب[،,]? )?اذا(?! سمحت\b)\b|^(?:so )?if\b|\bwhat (?:would happen|happens) if\b"
)
_RATE = r"(?P<rate>[0-9]{1,4}(?:\.[0-9]{1,2})?) ?(?:%|percent|per cent|بالمئه|بالمائه|بالميه|في المئه)"
_DOWN = (r"انخفضت?|نقصت?|قلت?|نزلت?|تراجعت?|خفضنا|قللنا|ينخفض|يقل|ينقص|"
         r"decrease[ds]?|decline[ds]?|drop(?:s|ped)?|falls?|fell|went down|go(?:es)? down")
_UP = (r"زادت?|ارتفعت?|زدنا|رفعنا|يزيد|يرتفع|"
       r"increase[ds]?|rise[sn]?|rose|gr(?:ow[sn]?|ew)|went up|go(?:es)? up")
_VERB = rf"(?:(?P<down>{_DOWN})|{_UP})"
_ARABIC = re.compile(
    r"(?:طيب[،,]? )?(?:(?:(?:وش|ايش|كم|ماذا|ما الذي) (?:راح )?(?:يصير|بيصير|يكون|يصبح|يحدث)"
    r"(?: العدد)?) |ماذا )?(?:و?لو|اذا) "
    # Try a bare verb first so "بنسبة" cannot be mistaken for the population.
    rf"{_VERB}(?: (?P<subject>[\w ]+?))?? (?:بنسبه ?|بمقدار |ب ?)?{_RATE}"
    r"(?:[،,]? (?:كم|وش) (?:راح )?(?:يكون|يصير|بيصير|يصبح)(?: العدد| عددهم| الاجمالي)?)?"
)
_ENGLISH = re.compile(
    r"(?:so )?(?:what[ -]if|what (?:would happen|happens) if|if|suppose|assuming) "
    rf"(?P<subject>[\w ]+?) (?:were to )?{_VERB} (?:by )?{_RATE}"
    r"(?:,? (?:what would (?:it|the count) be|how many would that be))?"
)
_YEAR = re.compile(r" (?:(?:في |ل)?(?:عام |سنه )?|in |for )([1-9][0-9]{3})$")
_GENERIC = re.compile(r"العدد(?: الفعلي)?|الاجمالي|الرقم|عددهم|it|(?:the )?(?:actual )?(?:count|number|total)")
_STAFF = re.compile(
    r"(?:(?:اجمالي )?(?:عدد|اعداد) )?(?:العاملين|الموظفين|الكوادر)"
    r"(?P<ar> (?:في |ب)مراكز الرعايه (?:الصحيه )?الاوليه (?:التابعه )?لوزاره الصحه)?|"
    r"(?:the )?(?:total )?(?:number of )?(?:staff(?:ing)?|workforce|employees)(?: count)?"
    r"(?P<en> (?:at|in|across) (?:the )?(?:ministry of health|moh) primary (?:health ?)?care cent(?:er|re)s)?"
)
_PATIENTS = re.compile(
    r"(?:(?:اجمالي )?(?:عدد|اعداد) )?(?:المنومين|التنويم)"
    r"(?P<ar> (?:في |ب)مستشفيات (?:المملكه|السعوديه)(?: بجميع القطاعات الصحيه)?)?|"
    r"(?:the )?(?:total )?(?:number of inpatients|inpatients|inpatient (?:count|total))"
    r"(?P<en> (?:in|across|at) (?:all )?(?:ksa|saudi) hospitals)?"
)


def _baseline(subject: str, previous: AnnualRequest | None) -> AnnualRequest | None:
    if not subject or _GENERIC.fullmatch(subject):
        return previous
    # A year can only label a fully specified population. A year after the
    # percentage could refer to the future and is deliberately not accepted.
    leading = re.fullmatch(r"(?:the )?([1-9][0-9]{3}) ([a-z ]+)", subject)
    if leading:
        subject = f"{leading[2]} in {leading[1]}"
    year = _YEAR.search(subject)
    if year:
        subject = subject[:year.start()].rstrip()
    for target, pattern in (("total_workforce", _STAFF), ("total_inpatients", _PATIENTS)):
        match = pattern.fullmatch(subject)
        if match is None:
            continue
        if year:
            if (match["ar"] or match["en"]) and intent_parser._scope_matches(subject, target):
                return AnnualRequest(target=target, year=int(year[1]), kind="actual")
            return None
        return previous if previous and previous.target == target else None
    return None


def resolve(question: str, previous: AnnualRequest | None) -> WhatIf | None:
    # Keep signs, decimal separators and punctuation until the entire request
    # matches. Dropping punctuation could silently turn -2.5 into a gain.
    text = unicodedata.normalize("NFC", intent_parser._wording(question)).casefold()
    text = "".join(c for c in text if c != "ـ" and not unicodedata.combining(c))
    text = " ".join(text.translate(_FOLD).split()).rstrip("؟?!.").rstrip()
    # Arabic keyboards can append an Arabic Letter Mark to a percent sign.
    text = text.replace("%\u061c", "%")
    conditional_rate = "%" in text and re.search(r"\b(?:if|اذا(?! سمحت\b))\b", text)
    if not _MARKER.search(text) and not conditional_rate:
        return None
    match = _ARABIC.fullmatch(text) or _ENGLISH.fullmatch(text)
    if not match:
        return WhatIf()
    whole, _, fraction = match["rate"].partition(".")
    points = int(whole) * 100 + int(fraction.ljust(2, "0"))
    if match["down"]:
        points = -points
    if not valid_assumption(points):
        return WhatIf()
    return WhatIf(points, _baseline(match["subject"] or "", previous))
