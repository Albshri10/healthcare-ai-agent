"""Render one validated annual result in Arabic or English.

The model parses the question once. Formatting never queries a database, calls
a model, or recomputes a KPI. The original turn keeps the unrounded values.
"""

from dataclasses import dataclass
from math import isfinite
from pathlib import PureWindowsPath
import re
from typing import Literal

import pandas as pd

from src.agent import intent_parser
from src.agent.contracts import AnnualResult
from src.agent.decision_loop import AgentResult
from src.agent.decision_support import Scenario
from src.agent.forecasting_tool import ForecastComparison
from src.agent.intent_parser import QuestionTurn, ScopeHint, clarification_scope


Language = Literal["ar", "en"]


@dataclass(frozen=True, slots=True)
class Answer:
    text: str
    language: Language
    turn: QuestionTurn
    generated: bool = False


def _language(question: str, language: Language | None) -> Language:
    if language not in (None, "ar", "en"):
        raise ValueError("Choose 'ar', 'en' or None.")
    if language:
        return language
    # Eastern Arabic digits alone do not make an English question Arabic.
    return "ar" if any(c.isalpha() and "\u0600" <= c <= "\u06ff" for c in question) else "en"


def _metric(row: AnnualResult, ar: bool) -> str:
    if row.request.target == "total_inpatients":
        return ("عدد المنوّمين في مستشفيات المملكة بجميع القطاعات الصحية" if ar
                else "the inpatient count across all health sectors in Saudi hospitals")
    return ("عدد العاملين في مراكز الرعاية الصحية الأولية التابعة لوزارة الصحة" if ar
            else "the staff count at Ministry of Health primary care centers")


def _sources(ar: bool, *rows: AnnualResult, extra: tuple[str, ...] = ()) -> str:
    names = dict.fromkeys(
        PureWindowsPath(path).name for row in rows if row.evidence
        for path in row.evidence.source_files
    )
    names.update(dict.fromkeys(PureWindowsPath(path).name for path in extra))
    files = "، ".join(names) if ar else ", ".join(names)
    return f"البيانات من {files}" if ar else f"Data from {files}"


def _observed_clause(row: AnnualResult, ar: bool) -> str:
    year = row.request.year
    if ar:
        return f"بلغ {_metric(row, ar)} {row.value:,} عام {year}"
    if row.request.target == "total_inpatients":
        return f"Saudi hospitals across all health sectors recorded {row.value:,} inpatients in {year}"
    return f"Ministry of Health primary care centers had {row.value:,} staff members in {year}"


def _observed(row: AnnualResult, ar: bool) -> str:
    return _observed_clause(row, ar) + "."


def _percent(value: float, ar: bool) -> str:
    magnitude = abs(value)
    if 0 < magnitude < 0.01:
        return "أقل من 0.01%" if ar else "less than 0.01%"
    return f"{magnitude:.2f}%"


def _annual_change(previous: AnnualResult, current: AnnualResult, pct: float, ar: bool) -> str:
    metric = _metric(current, ar)
    first, last = previous.request.year, current.request.year
    if pct == 0:
        return (f"استقر {metric} عند {current.value:,} في عامي {first} و{last}." if ar
                else f"In {first} and {last}, {metric} stayed at {current.value:,}.")
    rate = _percent(pct, ar)
    if ar:
        verb = "ارتفع" if pct > 0 else "انخفض"
        return (f"{verb} {metric} بنسبة {rate}، من {previous.value:,} عام {first} "
                f"إلى {current.value:,} عام {last}.")
    verb = "rose" if pct > 0 else "fell"
    return (f"From {first} to {last}, {metric} {verb} by {rate}, "
            f"from {previous.value:,} to {current.value:,}.")


_GROUPS = {
    "Physicians": ("الأطباء", "physicians"),
    "Dentists": ("أطباء الأسنان", "dentists"),
    "Nurses": ("التمريض", "nurses"),
    "Midwives": ("القبالة", "midwives"),
    "Pharmacists": ("الصيادلة", "pharmacists"),
    "Allied health Personnel": ("المهن الصحية المساندة", "allied health personnel"),
    "MoH": ("مستشفيات وزارة الصحة", "Ministry of Health hospitals"),
    "Other Governmental Sector": ("المستشفيات الحكومية الأخرى", "other government hospitals"),
    "Private Sector": ("مستشفيات القطاع الخاص", "private hospitals"),
}


def _breakdown(result: AgentResult, delta: int, ar: bool) -> str:
    if not result.components:
        return ("لا يتوفر تفصيل موثوق يبيّن أين حدث التغيّر." if ar else
                "A verified breakdown of the change is unavailable.")
    rows = sorted(result.components, key=lambda r: -abs(r.difference))
    same = [r for r in rows if r.difference * delta > 0]
    offsets = sum(abs(r.difference) for r in rows if r.difference * delta < 0)
    if ar:
        movements = [f"{_GROUPS[r.group][0]} بمقدار {abs(r.difference):,}" for r in same]
        verb = "ارتفع" if delta > 0 else "انخفض"
        line = f"{verb} العدد في " + "، وفي ".join(movements) + "."
        if offsets:
            reverse = "انخفاض" if delta > 0 else "ارتفاع"
            line += f" وقابل ذلك {reverse} إجمالي قدره {offsets:,} في بقية الفئات."
    else:
        adjective = "more" if delta > 0 else "fewer"
        groups = [_GROUPS[r.group][1] for r in same]
        if result.actual.request.target == "total_inpatients":
            groups = ["inpatients in " + g for g in groups]
        movements = [f"{abs(r.difference):,} {adjective} {g}" for r, g in zip(same, groups)]
        line = "The data show " + ", ".join(movements) + "."
        if offsets:
            reverse = "decrease" if delta > 0 else "increase"
            line += f" The other groups recorded a combined {reverse} of {offsets:,}."
    return line


def _explain_change(result: AgentResult, ar: bool) -> str:
    """Describe contributions separately from hypotheses that need additional records."""
    change = result.year_over_year
    if not change or change.status != "observed" or not change.previous or change.yoy_pct is None:
        return _failure(None, ar)
    before, now = change.previous, change.current
    delta = now.value - before.value
    sources = _sources(ar, before, now, extra=tuple(s for row in result.components for s in row.sources))
    if not delta:
        return f"{_annual_change(before, now, change.yoy_pct, ar)}\n{sources}"
    metric = _metric(now, ar)
    first, last = before.request.year, now.request.year
    rate = _percent(change.yoy_pct, ar)
    if ar:
        verb = "ارتفع" if delta > 0 else "انخفض"
        facts = (f"{verb} {metric} بمقدار {abs(delta):,} ({rate})، "
                 f"من {before.value:,} عام {first} إلى {now.value:,} عام {last}.")
    else:
        verb = "rose" if delta > 0 else "fell"
        facts = (f"From {first} to {last}, {metric} {verb} by {abs(delta):,} ({rate}), "
                 f"from {before.value:,} to {now.value:,}.")
    if now.request.target == "total_workforce":
        flow = ("عدد المنضمين إلى المراكز أكبر من عدد المغادرين" if delta > 0 else
                "عدد المغادرين للمراكز أكبر من عدد المنضمين إليها")
        english = "more staff joined than left" if delta > 0 else "more staff left than joined"
        focus = ""
        focus_en = ""
        if result.components:
            lead = (max if delta > 0 else min)(result.components, key=lambda r: r.difference)
            if sum(r.difference == lead.difference for r in result.components) == 1:
                focus = f"، وابدأ بفئة {_GROUPS[lead.group][0]}"
                focus_en = f", starting with {_GROUPS[lead.group][1]}"
        check = (f"الأعداد وحدها ما تثبت السبب. ممكن يكون {flow}، أو تغيّرت المراكز المشمولة في الحصر. "
                 f"للتحقق، قارن سجلات التعيين والمغادرة والنقل وقوائم المراكز للسنتين{focus}." if ar else
                 f"These counts alone cannot establish a cause. Possible explanations include changes in "
                 f"reporting coverage or a staffing imbalance ({english}). Check hiring, departures, "
                 f"transfers and the lists of reporting centers for both years{focus_en}.")
    else:
        check = ("الأعداد وحدها ما تثبت السبب. قد يتغيّر عدد إحالات التنويم أو نطاق المستشفيات المشمولة. "
                 "للتحقق، قارن سجلات الإحالات وقوائم المستشفيات المبلّغة في السنتين." if ar else
                 "These counts alone cannot establish a cause. Referrals or reporting coverage may have "
                 "changed. Compare referral records and lists of reporting hospitals for both years.")
    return "\n".join((facts, _breakdown(result, delta, ar), check, sources))


def _review_change(result: AgentResult, ar: bool) -> str:
    """Explain the observed pattern and separate checks from conditional planning."""
    review, change = result.review, result.year_over_year
    if not review or not change or not change.previous or change.yoy_pct is None:
        return _failure(None, ar)
    before, now = change.previous, change.current
    year = now.request.year
    prior = review.prior
    rows = (prior.previous, before, now) if prior else (before, now)
    source = _sources(ar, *rows, extra=tuple(s for row in result.components for s in row.sources))
    summary = _annual_change(before, now, change.yoy_pct, ar)
    if review.pattern == "flat":
        note = ("تحقّق من التغيّر داخل الفئات. قد تتوازن الزيادات والانخفاضات ويبقى الإجمالي ثابتًا."
                if ar else "Check the individual groups. Offsetting changes can leave the total unchanged.")
        return "\n".join((summary, note, source))

    falling = change.yoy_pct < 0
    if prior:
        earlier = _percent(prior.yoy_pct, ar)
        start, middle = prior.previous.request.year, before.request.year
        if review.pattern == "continued":
            direction = "الانخفاض" if falling else "الارتفاع"
            verb = "fell" if falling else "rose"
            pattern = (f"تكرّر {direction} في آخر مقارنتين سنويتين. بلغت نسبته {earlier} بين عامي {start} و{middle}."
                       if ar else f"The count {verb} in both annual comparisons, "
                       f"with a change of {earlier} from {start} to {middle}.")
        elif review.pattern == "reversed":
            verb = "ارتفع" if falling else "انخفض"
            previous_verb = "rose" if falling else "fell"
            pattern = (f"انعكس الاتجاه. كان العدد قد {verb} بنسبة {earlier} بين عامي {start} و{middle}."
                       if ar else f"The direction reversed. The count {previous_verb} by {earlier} "
                       f"from {start} to {middle}.")
        else:
            pattern = (f"جاء التغيّر بعد استقرار العدد بين عامي {start} و{middle}." if ar else
                       f"The count had been unchanged from {start} to {middle}.")
    else:
        pattern = ("تتوفر مقارنة سنوية واحدة فقط لهذه الفترة، فلا يمكن تأكيد تكرار التغيّر." if ar else
                   "Only one annual comparison is available here, so persistence cannot be established.")
    lines = []
    if review.leaders:
        names = (" و" if ar else ", ").join(_GROUPS[r.group][0 if ar else 1] for r in review.leaders)
        amount = abs(review.leaders[0].difference)
        change_ar = "انخفاض" if falling else "ارتفاع"
        change_en = "decline" if falling else "increase"
        per_group = len(review.leaders) > 1
        staff = now.request.target == "total_workforce"
        groups, group = ("الفئات", "فئة") if staff else ("القطاعات", "قطاع")
        each = f" لكل {group}" if per_group else ""
        noun = ("staff member" if staff else "inpatient") + ("" if amount == 1 else "s")
        lines.append(f"ابدأ بمراجعة {names}. في عام {year} بلغ أكبر {change_ar} عددي بين {groups} {amount:,}{each}."
                     if ar else f"Start with {names}. The largest {change_en} across "
                     f"{'occupations' if staff else 'sectors'} in {year} was {amount:,} {noun}"
                     f"{' per group' if per_group else ''}.")
    lines.extend((summary, pattern))
    if not review.leaders:
        lines.append("لا يتوفر تفصيل موثوق لترتيب الفئات." if ar else
                     "A verified breakdown for prioritizing groups is unavailable.")

    if now.request.target == "total_workforce":
        lines.append("تحقّق من ثبات المراكز المشمولة بالحصر، ثم راجع سجلات التعيين والمغادرة والنقل."
                     if ar else "Check which centers reported in both years, then review hiring, departures and transfers.")
        if falling and review.pattern == "continued":
            lines.append("الانخفاض وحده لا يثبت وجود عجز. قارن الزيارات بساعات عمل الكوادر في كل مركز. "
                         "ادرس إعادة التوزيع فقط إذا تأكّد عجز في مركز وفائض في آخر." if ar else
                         "The decline alone does not establish a shortage. Compare visits with staff hours "
                         "at each center. Consider redistribution only after verifying both a local shortfall "
                         "and a surplus elsewhere.")
        else:
            lines.append("قبل تعديل خطة الكوادر، راجع حجم الزيارات وساعات العمل والشواغر في كل مركز."
                         if ar else "Before revising staffing plans, check visits, staff hours and vacancies by center.")
    else:
        lines.append("قارن سجلات الإحالات وقوائم المستشفيات المبلّغة في السنتين. "
                     "قبل تعديل خطة الأسرّة، راجع الإشغال ومدة الإقامة لكل مستشفى خلال الفترة نفسها."
                     if ar else "Compare referrals and reporting hospitals across the two years. "
                     "Before changing bed plans, review occupancy and length of stay for each hospital "
                     "over the same period.")
    return "\n".join((*lines, source))


def _approx(value: float, ar: bool) -> str:
    if 0 < value < 1:
        return "أقل من واحد" if ar else "less than one"
    return f"نحو {value:,.0f}" if ar else f"about {value:,.0f}"


def _comparison_text(comparison: ForecastComparison, ar: bool) -> str:
    """Lead with the tool's signed difference, then show both counts in context."""
    a, f = comparison.actual, comparison.forecast
    delta, pct = comparison.difference, comparison.difference_pct
    first, last = a.request.year, f.request.year
    forecast = (f"التقدير الاستكشافي لعام {last}" if ar
                else f"The exploratory forecast for {last}")
    baseline = f"العدد الفعلي لعام {first}" if ar else f"the observed count for {first}"
    if delta == 0:
        line = (f"{forecast} يساوي {baseline}." if ar
                else f"{forecast} matches {baseline}.")
    else:
        amount = _approx(abs(delta), ar)
        rate = f" ({_percent(pct, ar)})" if pct is not None else ""
        if ar:
            direction = "أعلى" if delta > 0 else "أقل"
            line = f"{forecast} {direction} من {baseline} ب{amount}{rate}."
        else:
            direction = "above" if delta > 0 else "below"
            line = f"{forecast} is {amount}{rate} {direction} {baseline}."
    if pct is None:
        line += (" لا يمكن حساب نسبة التغيّر لأن العدد الفعلي صفر." if ar
                 else " Percentage change is undefined because the observed count was zero.")
    observed = _observed_clause(a, ar)
    size = _approx(f.value, ar)
    counts = (f"{observed}، ويُتوقّع أن يبلغ {size} عام {last}." if ar
              else f"{observed}, compared with a forecast of {size} for {last}.")
    return f"{line}\n{counts}"


def _forecast_note(row: AnnualResult, ar: bool) -> str:
    names = {
        "simple_exponential_smoothing": ("التمهيد الأسي البسيط", "simple exponential smoothing"),
        "historical_mean": ("المتوسط التاريخي", "the historical mean"),
        "linear_regression": ("الانحدار الخطي", "linear regression"),
        "naive": ("آخر قيمة مرصودة", "the last observed value"),
    }
    method = names.get(row.selected_model)
    year = row.history_end_year
    if ar:
        lead = f"استند التوقّع إلى {method[0]} وبيانات حتى عام {year}." if method else f"آخر سنة مرصودة هي {year}."
        warning = "لم تُختبر دقة النموذج على بيانات لاحقة مستقلة."
    else:
        lead = (f"The estimate uses {method[1]} and data through {year}." if method
                else f"The last observed year was {year}.")
        warning = "Future accuracy has not been independently verified."
    # Localize known, structured metadata without copying unchecked prose.
    periods = re.match(r"Annual test periods: (\d+)\.", row.limitation or "")
    if periods:
        n = int(periods.group(1))
        if ar:
            duration = "سنتين" if n == 2 else f"{n} سنوات" if 3 <= n <= 10 else f"{n} سنة"
            warning = f"اختير النموذج بناءً على اختبار شمل {duration}. {warning}"
        else:
            unit = "year" if n == 1 else "years"
            warning = f"Model selection used {n} test {unit}. {warning}"
    return f"{lead} {warning}"


def _abstention(row: AnnualResult, ar: bool) -> str:
    reason = row.reason or ""
    if reason.startswith(("At least ", "Too few observed test years")):
        detail = ("عدد السنوات المتاحة لا يكفي لاختبار النماذج ومقارنتها." if ar
                  else "There are too few years to evaluate and compare the models.")
    elif reason.startswith("Multiple models tied"):
        detail = ("تعادلت النماذج في مقياسي الخطأ." if ar
                  else "Several models tied on both error measures.")
    elif reason.startswith("MAE and RMSE favor"):
        detail = ("اختلف مقياسا الخطأ في اختيار أفضل نموذج." if ar
                  else "The two error measures favored different models.")
    elif "produced no valid next-year count" in reason:
        detail = ("لم ينتج النموذج قيمة صالحة للسنة التالية." if ar
                  else "The selected model did not produce a valid count for the next year.")
    else:
        detail = ("لم تتوفر مقارنة مكتملة تسمح باختيار نموذج واحد." if ar
                  else "There was insufficient evidence to select a single model.")
    year, metric = row.request.year, _metric(row, ar)
    if ar:
        return f"امتنع النظام عن تقدير {metric} لعام {year}. {detail}"
    return f"No forecast was issued for {metric} in {year}. {detail}"


def clarification_prompt(missing: tuple[str, ...], year: int | None, scope: ScopeHint, *, ar: bool) -> str:
    """Use the same choice for the visible question and the optional session."""
    prompts = []
    if "target" in missing:
        if scope == "mixed":
            return ("عدد المنوّمين يشمل مستشفيات المملكة بجميع القطاعات، وعدد العاملين يخص "
                    "مراكز الرعاية الأولية التابعة للوزارة. اختلاف النطاقين يمنع استنتاج علاقة سببية "
                    "من هذين المؤشرين وحدهما. أيّ المؤشرين تريد تحليله؟" if ar else
                    "Inpatients cover all Saudi hospital sectors. Staffing covers Ministry of Health "
                    "primary care centers. These two series alone cannot establish causation. "
                    "Which metric would you like to examine?")
        if scope == "unsupported_workforce":
            return ("هذا الطلب خارج نطاق التحليل السنوي الحالي. بيانات العاملين السنوية المتاحة تخص "
                    "مراكز الرعاية الصحية الأولية التابعة لوزارة الصحة فقط." if ar else
                    "That request is outside the current annual analysis. Annual staffing counts "
                    "cover only Ministry of Health primary care centers.")
        if scope == "unsupported":
            return ("هذا المؤشر خارج نطاق التحليل السنوي الحالي. أستطيع عرض عدد المنوّمين في "
                    "مستشفيات المملكة أو عدد العاملين في مراكز الرعاية الأولية التابعة لوزارة الصحة." if ar
                    else "This measure is outside the current annual analysis. I can report inpatient "
                    "counts across Saudi hospitals or staffing at Ministry of Health primary care centers.")
        if scope == "total_workforce":
            prompts.append("هل تقصد العاملين في مراكز الرعاية الأولية التابعة لوزارة الصحة؟" if ar
                           else "Do you mean staff at Ministry of Health primary care centers?")
        elif scope == "total_inpatients":
            prompts.append("هل تقصد إجمالي المنوّمين في مستشفيات المملكة بجميع القطاعات؟" if ar
                           else "Do you mean the total inpatient count across all Saudi hospital sectors?")
        else:
            prompts.append("هل تقصد المنوّمين في مستشفيات المملكة أم موظفي مراكز الرعاية الأولية التابعة لوزارة الصحة؟"
                           if ar else "Do you mean Saudi hospital inpatients or staff at Ministry of Health primary care centers?")
    if "intent" in missing:
        prompts.append("هل تريد العدد الفعلي، أم التغيّر السنوي، أم توقعًا، أم مقارنة الفعلي بتوقع السنة التالية؟"
                       if ar else "Do you want a count, annual change, a forecast, or a comparison with next year's forecast?")
    if "year" in missing:
        prompts.append("ما السنة المطلوبة؟" if ar else "Which year should I use?")
    if year is not None and "year" not in missing:
        if "target" in missing and scope is not None:
            prompts[0] = (f"{prompts[0][:-1]} لعام {year}؟" if ar
                          else f"{prompts[0][:-1]} in {year}?")
        else:
            prompts[0] = (f"لعام {year}، {prompts[0]}" if ar
                          else f"For {year}, " + prompts[0][0].lower() + prompts[0][1:])
    return " ".join(prompts)


def _failure(reason: str | None, ar: bool) -> str:
    # Keep raw exception text, credentials and internal field names out of replies.
    if reason == "Local model unavailable.":
        return ("تعذر الاتصال بالنموذج المحلي. تأكد من تشغيله ثم حاول مجددًا." if ar
                else "The local model is unavailable. Check that it is running and try again.")
    if reason == "Invalid model response.":
        return ("تعذر فهم السؤال بدقة. هل يمكنك إعادة صياغته؟" if ar
                else "I could not interpret that request reliably. Could you rephrase it?")
    if reason in ("Could not access the primary data source.", "Could not access the forecasting data source."):
        return ("تعذر الوصول إلى مصدر البيانات. حاول مرة أخرى بعد التحقق من الاتصال." if ar
                else "I could not reach the data source. Check the connection and try again.")
    return ("تعذر التحقق من النتيجة المطلوبة." if ar else "I could not verify the requested result.")


def _partial(row: AnnualResult | None, message: str, ar: bool) -> str:
    if row is not None and row.status == "observed":
        return f"{_observed(row, ar)} {message}\n{_sources(ar, row)}"
    return message


def _unavailable(turn: QuestionTurn, ar: bool) -> str:
    result = turn.result
    a, f, change = result.actual, result.forecast, result.year_over_year
    if a and a.status == "unavailable":
        metric, year, last = _metric(a, ar), a.request.year, a.history_end_year
        line = (f"لا تتوفر بيانات فعلية عن {metric} لعام {year}." if ar
                else f"No observed value is available for {metric} in {year}.")
        if last is not None:
            line += f" آخر سنة مرصودة هي {last}." if ar else f" The last observed year is {last}."
        return line
    if change and a and a.status == "observed":
        prev = change.previous
        if prev and prev.status == "observed" and prev.value == 0:
            line = (f"لا يمكن حساب نسبة التغيّر لأن العدد في عام {prev.request.year} كان صفرًا." if ar
                    else f"Percentage change is undefined because the count in {prev.request.year} was zero.")
            return f"{_observed(a, ar)} {line}\n{_sources(ar, prev, a)}"
        line = ("لا تتوفر قيمة فعلية للسنة السابقة لحساب التغيّر." if ar
                else "The previous year's count is unavailable, so annual change cannot be calculated.")
        return _partial(a, line, ar)
    # A comparison can stop after observing an older baseline, before forecasting.
    if f or (a and a.status == "observed"):
        year = f.request.year if f else a.request.year + 1
        last = f.history_end_year if f else a.history_end_year
        line = f"لا يتوفر تقدير لعام {year}." if ar else f"No forecast is available for {year}."
        if last is not None and year != last + 1:
            line += (f" آخر سنة مرصودة هي {last}، لذا يمكن تقدير عام {last + 1} فقط." if ar
                     else f" Observations end in {last}, so only {last + 1} is within the one-year horizon.")
        return _partial(a, line, ar)
    return "البيانات المطلوبة غير متاحة." if ar else "The requested data are unavailable."


def _scenario(case: Scenario, ar: bool) -> str:
    base = case.baseline
    change = case.difference
    if ar:
        assumption = "زيادة" if case.basis_points > 0 else "انخفاض" if case.basis_points < 0 else "تغيّر"
        detail = (f"بزيادة قدرها {change:,}" if change > 0 else
                  f"بانخفاض قدره {-change:,}" if change < 0 else "دون فرق")
        line = (f"سيناريو افتراضي على أساس {_metric(base, True)} لعام {base.request.year}.\n"
                f"مع افتراض {assumption} بنسبة {case.percent}، يصبح العدد بعد التقريب "
                f"{case.value:,} مقابل {base.value:,} فعليًا، {detail}."
                "\nالنسبة من اختيارك، ولا تمثّل النتيجة توقّعًا للسنة القادمة.")
    else:
        assumption = "increase" if case.basis_points > 0 else "decrease" if case.basis_points < 0 else "change"
        delta = "more" if change > 0 else "fewer"
        detail = f"{abs(change):,} {delta}" if change else "no change"
        line = (f"What-if scenario based on {_metric(base, False)} in {base.request.year}.\n"
                f"With an assumed {assumption} of {case.percent}, the rounded count would be "
                f"{case.value:,} compared with the observed {base.value:,} ({detail})."
                "\nThis calculation uses your assumption. It does not forecast next year’s count.")
    return f"{line}\n{_sources(ar, base)}"


def _render(question: str, turn: QuestionTurn, ar: bool) -> str:
    result = turn.result
    a, f, change, comparison = result.actual, result.forecast, result.year_over_year, result.comparison
    if result.status == "scenario" and result.scenario and result.scenario.baseline == a:
        return _scenario(result.scenario, ar)
    if result.status == "reviewed_change":
        return _review_change(result, ar)
    if result.status == "explained_change":
        return _explain_change(result, ar)
    if result.status == "explained":
        actual = ("«فعلي» يعني أن العدد مسجّل في بيانات السنة نفسها." if ar else
                  "An actual count is the number recorded in the data for that year.")
        forecast = ("«تقديري» يعني أن النموذج توقّع العدد باستخدام بيانات السنوات السابقة." if ar else
                    "A forecast is the model’s estimate based on earlier years of data.")
        if result.topic == "actual":
            return actual
        if result.topic == "forecast":
            return forecast
        return f"{actual} {forecast}"
    if result.status == "needs_clarification":
        year = turn.parsed.checked.year if turn.parsed else None
        return clarification_prompt(result.missing_fields, year, clarification_scope(question), ar=ar)
    if result.status == "unsupported":
        return "هذا الطلب خارج نطاق التحليل السنوي المتاح." if ar else "This request is outside the supported annual analysis."
    if result.status == "error":
        return _partial(a, _failure(result.reason, ar), ar)
    if result.status == "unavailable":
        return _unavailable(turn, ar)
    if result.status == "abstained" and f and f.status == "abstained":
        if a and a.status == "observed":
            return _partial(a, _abstention(f, ar), ar)
        return f"{_abstention(f, ar)}\n{_sources(ar, f)}"
    if result.status == "observed" and a and a.status == "observed":
        if change is None:
            return f"{_observed(a, ar)}\n{_sources(ar, a)}"
        prev = change.previous
        if (change.status == "observed" and change.current == a and prev and prev.status == "observed"
                and prev.request.target == a.request.target and prev.request.year + 1 == a.request.year
                and change.yoy_pct is not None and isfinite(change.yoy_pct)):
            line = _annual_change(prev, a, change.yoy_pct, ar)
            return f"{line}\n{_sources(ar, prev, a)}"
    if result.status in ("forecasted", "compared") and f and f.status == "forecasted":
        if result.status == "forecasted":
            year, size = f.request.year, _approx(f.value, ar)
            if ar:
                line = f"يبلغ التقدير الاستكشافي ل{_metric(f, ar)} لعام {year} {size}."
            else:
                group = ("inpatients in Saudi hospitals across all health sectors"
                         if f.request.target == "total_inpatients"
                         else "staff members at Ministry of Health primary care centers")
                line = f"The exploratory forecast for {year} is {size} {group}."
            return f"{line}\n{_forecast_note(f, ar)}\n{_sources(ar, f)}"
        if (a and a.status == "observed" and comparison and comparison.status == "compared"
                and comparison.actual == a and comparison.forecast == f
                and a.request.target == f.request.target and a.request.year == f.history_end_year
                and comparison.difference is not None and isfinite(comparison.difference)
                and ((a.value == 0 and comparison.difference_pct is None)
                     or (a.value > 0 and comparison.difference_pct is not None and isfinite(comparison.difference_pct)))):
            return f"{_comparison_text(comparison, ar)}\n{_forecast_note(f, ar)}\n{_sources(ar, a, f)}"
    return _failure(None, ar)


def format_answer(question: str, turn: QuestionTurn, *, language: Language | None = None) -> str:
    """Format an existing turn again, for example in the other language."""
    return _render(question, turn, _language(question, language) == "ar")


def answer_question(question: str, *, language: Language | None = None,
                    primary_kpis: dict[str, pd.DataFrame] | None = None) -> Answer:
    """Run the local parser and agent once. Preserve the complete turn for audit."""
    lang = _language(question, language)
    turn = intent_parser.run_question(question, primary_kpis=primary_kpis)
    return Answer(_render(question, turn, lang == "ar"), lang, turn)
