"""Resolve follow-ups about observed changes without appending chat text to a model prompt."""

import re

from src.agent import intent_parser as parser
from src.agent.contracts import AnnualRequest, Target
from src.agent.intent_parser import Fields

# Only complete, bounded questions can reuse a previous population. An added
# qualifier (e.g. Riyadh, nurses or a private employer) must never be discarded.
_CAUSE = (
    r"ليش|ليه|لماذا|(?:وش|ايش|ما|شنو) (?:هو |هي )?(?:ال)?(?:سبب|اسباب)|وش اللي خل[ىي]|"
    r"(?:ال)?اسباب (?:ال)?محتمله|فسر|تفسير|why|what (?:could |might )?(?:explain|explains|caused|cause)|"
    r"(?:possible )?(?:causes?|reasons?)|what (?:are|were|is|s) (?:the )?(?:possible )?(?:causes?|reasons?)|"
    r"can you explain|explain"
)
_MOVEMENT = (
    r"(?:هال|ال)?(?:انخفاض|نزول|تراجع|هبوط|زياده|ارتفاع|تغير|فرق)|"
    r"(?:انخفض|نقص|نزل|قل|تراجع|هبط|ارتفع|تغير|زاد)ت?|ينخفض|يرتفع|يزيد|يتراجع|يتغير|يقل|"
    r"decreas(?:e|ed)|declin(?:e|ed)|drop(?:ped)?|fall|fell|go down|went down|"
    r"increas(?:e|ed)|ris(?:e|en)|rose|go up|went up|chang(?:e|ed)|difference"
)
_STAFF = r"(?:ال)?(?:عاملين|موظفين|موظفي|كوادر)|staff(?:ing)?|employees|workers|workforce"
_INPATIENTS = r"(?:ال)?(?:منومين|تنويم)|inpatients?"
_PHC = (r"ب?مراكز الرعايه (?:الصحيه )?الاوليه|(?:التابعه )?ل?وزاره الصحه|"
        r"(?:primary (?:health ?)?care|phc) cent(?:er|re)s|moh|ministry of health")
_NATIONAL = r"ب?مستشفيات (?:المملكه|السعوديه)|(?:saudi|ksa) hospitals"
_WORDS = re.compile(
    rf"(?:{_CAUSE}|{_MOVEMENT}|{_STAFF}|{_INPATIENTS}|{_PHC}|{_NATIONAL}|"
    r"طيب|وش|ايش|ل?هذا|هذي|هالشي|ذلك|اللي|هنا|صار|كذا|لي|ما تغير|المحتمله|الممكنه|"
    r"(?:ال)?(?:عدد|اعداد|عددهم|اجمالي|نسبه|سنوي|سابق|رقم)|في|من|ال[ىي]|بين|مقارنه|عن|و|ب?عام|سنه|"
    r"did|do|does|the|that|this|it|its|total|counts?|numbers?|of|in|for|from|to|and|"
    r"between|at|across|year|annual|here|please|so|behind|possible|\d{4}|و\d{4})\b"
)


def asks_for_review(question: str) -> bool:
    """A short review request must not silently inherit a different year or subgroup."""
    return bool(re.fullmatch(
        r"(?:طيب |so )?(?:"
        r"(?:وش|ايش|شنو|بماذا) (?:تنصح(?:ني|نا)?|تقترح)(?: (?:اراجع|نراجع|اسوي|نسوي)(?: اول| الحين)?| الحين)?|"
        r"(?:وش|ايش|شنو|ما) (?:هي )?(?:توصياتك|التوصيات|الخطوه التاليه|اولويه المراجعه|الحلول المقترحه)|"
        r"(?:وش|ايش) (?:اراجع|نراجع|اسوي|نسوي)(?: اول| الحين)?|"
        r"هل (?:الانخفاض|الارتفاع|التغير|الاتجاه) (?:مستمر|متكرر)|"
        r"what (?:(?:do|would) you (?:recommend|suggest)|should (?:i|we) (?:review|check|do)(?: first| next)?)|"
        r"(?:any |your )?recommendations|what (?:s|is) (?:next|the next step)|"
        r"(?:did (?:the |this )(?:decline|increase|trend) continue|is (?:the |this )trend persistent)"
        r")", parser._normalize(question),
    ))


def _metric(text: str) -> Target | None:
    if parser._mentions(text, _STAFF):
        return "total_workforce"
    if parser._mentions(text, _INPATIENTS):
        return "total_inpatients"
    return None


def restates_staff(question: str) -> bool:
    """Naming the centers alone does not confirm their employer."""
    return bool(re.fullmatch(r"(?:العاملين|الموظفين|الكوادر) (?:في |ب)مراكز الرعايه (?:الصحيه )?الاوليه",
                             parser._normalize(question)))


def resolve(question: str, previous: AnnualRequest | None) -> tuple[Fields, Target | None] | None:
    """Distinguish a change explanation from ordinary metrics, definitions and small talk."""
    text = parser._normalize(question)
    text = re.sub(r"^(?:طيب |so )", "", text)
    if not re.match(rf"(?:{_CAUSE})\b", text) or parser._label_topic(text):
        return None
    if not (parser._mentions(text, _MOVEMENT)
            or re.fullmatch(rf"(?:{_CAUSE})(?: المحتمله| الممكنه| here)?", text)):
        return None

    unknown = Fields("explain_change", None, None), None
    # Fail closed on an unrecognized subject, scope, denominator, or date range.
    if re.search(r"[-+−/]\s*\d|\d\s*[.,،%٪/+-]\s*\d|\d\s*[%٪]", question):
        return unknown
    if _WORDS.sub("", text).strip():
        return unknown
    years = [int(s) for s in re.findall(r"\d+", text)]
    if years and (min(years) < 1000 or len(years) > 2 or (len(years) == 2 and years[1] != years[0] + 1)):
        return unknown

    hint = _metric(text)
    staff_scope = parser._mentions(text, _PHC)
    hospital_scope = parser._mentions(text, _NATIONAL)
    if ((hint == "total_workforce" and (hospital_scope or parser._mentions(text, _INPATIENTS)))
            or (hint == "total_inpatients" and staff_scope)
            or (not hint and (staff_scope or hospital_scope))):
        return unknown

    complete = hint is not None and (parser._scope_matches(text, hint)
                                     or (hint == "total_inpatients" and hospital_scope))
    # An explicit different population never inherits the old year. The same
    # applies to an incomplete employer/facility qualifier.
    same = previous is not None and hint in (None, previous.target) and (
        complete or not (staff_scope or hospital_scope)
    )
    year = years[-1] if years else previous.year if same else None
    target = previous.target if same else hint if complete else None
    return Fields("explain_change", target, year), None if target else hint
