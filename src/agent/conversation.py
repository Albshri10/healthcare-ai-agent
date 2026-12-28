"""One pending question or a reference to one observed result per chat."""

from dataclasses import dataclass, replace
import re

import pandas as pd

from src.agent import answer_builder as builder
from src.agent import change_questions, decision_loop, dialogue, scenario_questions
from src.agent.contracts import AnnualRequest, Target
from src.agent.intent_parser import Fields, QuestionTurn


_YES = frozenset({"yes", "yeah", "نعم", "اي", "إي", "ايه", "إيه", "صحيح"})
_NO = frozenset({"no", "cancel", "لا", "إلغاء", "الغاء"})
# Re-ask on these slips. A spelling correction must never confirm a scope.
_UNCLEAR_REPLIES = frozenset({"نعن", "نعمم", "لاا", "yse", "yess", "noo"})
_YEAR_EDIT = re.compile(
    r"(?:(?:بس |لكن )?[أا]قصد (?:(?:عام|سن[ةه]) )?"
    r"|(?:but )?i (?:mean|meant) (?:the year )?)"
    r"(?P<number>[+\-\d./ ]+)"
)


@dataclass(frozen=True, slots=True)
class _Pending:
    fields: Fields
    proposed: Target | None
    language: builder.Language


@dataclass(frozen=True, slots=True)
class _FollowUp:
    confirm: bool = False
    year: int | None = None


def _year(text: str) -> int | None:
    if not re.fullmatch(r"\d{4}", text):
        return None
    year = int(text)
    return year if year >= 1000 else None


def _follow_up(token: str, pending: _Pending | None) -> _FollowUp | None:
    """Return None for a new question and an empty follow-up to ask again."""
    if not token or (pending is not None and token in _UNCLEAR_REPLIES):
        return _FollowUp()
    if re.fullmatch(r"[+\-\d.,/،\s]+", token):
        # A bare number only fills a missing year. Replacements must be explicit.
        if pending is not None and pending.fields.year is None:
            return _FollowUp(year=_year(token))
        return _FollowUp()

    text = " ".join(token.replace("،", " ").replace(",", " ").split())
    first, _, rest = text.partition(" ")
    confirm = first in _YES
    if confirm:
        emphasis, _, tail = rest.partition(" ")
        if emphasis in ("بالضبط", "exactly"):
            rest = tail
        if not rest:
            return _FollowUp(confirm=True)

    # Match the whole reply. Additional words can introduce a different scope.
    edit = _YEAR_EDIT.fullmatch(rest if confirm else text)
    if edit is None:
        return None
    year = _year(edit["number"])
    if year is None:
        return _FollowUp()  # An invalid correction cannot approve the old year.
    return _FollowUp(confirm=confirm, year=year)


def _pending(question: str, answer: builder.Answer) -> _Pending | None:
    turn = answer.turn
    if turn.result.status != "needs_clarification" or turn.parsed is None:
        return None
    fields = turn.parsed.checked
    if fields.intent is None:
        return None
    if fields.target is not None:
        if turn.result.missing_fields == ("year",):
            return _Pending(fields, None, answer.language)
        return None
    choice = builder.clarification_scope(question)
    if choice in ("total_inpatients", "total_workforce"):
        return _Pending(fields, choice, answer.language)
    return None


def _restart(language: builder.Language) -> builder.Answer:
    text = ("اكتب سؤالك كاملًا مع تحديد المؤشر والسنة." if language == "ar"
            else "Please ask a complete question with the metric and year.")
    result = decision_loop.AgentResult(
        status="needs_clarification", missing_fields=("intent", "target", "year")
    )
    return builder.Answer(text, language, QuestionTurn(None, result))


class AgentSession:
    """A verified metric and year may support change reviews or what-if questions.

    A new analytical question supersedes the pending request. A definition,
    greeting or help request preserves it. No question text, model output,
    KPI tables or previous answers are stored across calls.
    """

    def __init__(self) -> None:
        self._pending: _Pending | None = None
        self.observed: AnnualRequest | None = None

    def reset(self) -> None:
        self._pending = None
        self.observed = None

    def ask(self, question: str, *,
            primary_kpis: dict[str, pd.DataFrame] | None = None) -> builder.Answer:
        if not isinstance(question, str):
            raise TypeError("Expected a question string.")
        welcome, body = dialogue.opening(question)
        answer = self._respond(body or question, primary_kpis=primary_kpis)
        result = answer.turn.result
        if result.status in ("observed", "explained_change", "reviewed_change", "scenario") and result.actual:
            self.observed = result.actual.request
        if welcome and body:
            return replace(answer, text=f"{welcome} {answer.text}")
        return answer

    def _respond(self, question: str, *,
                 primary_kpis: dict[str, pd.DataFrame] | None) -> builder.Answer:
        token = question.strip().casefold().rstrip(".!؟?،,").strip()
        pending, previous = self._pending, self.observed
        self.reset()
        if token in _NO:
            return _restart(pending.language if pending else builder._language(question, None))
        reply = _follow_up(token, pending)
        # Never append free text or a changed subject to a previous request.
        if reply is None:
            language = builder._language(question, None)
            scenario = scenario_questions.resolve(question, previous)
            if scenario is not None:
                if scenario.baseline is None and pending:
                    # A hypothetical change cannot confirm a pending scope or year.
                    reply = self._complete(question, pending, primary_kpis)
                    intro = ("نحتاج العدد الفعلي أولًا. " if reply.language == "ar"
                             else "We need an observed count first. ")
                    return replace(reply, text=intro + reply.text)
                return self._scenario(question, scenario, language, primary_kpis)
            if change_questions.asks_for_review(question):
                if previous is None:
                    # Asking for advice cannot confirm an unresolved population.
                    if pending:
                        return self._complete(question, pending, primary_kpis)
                    text = ("اعرض العدد الفعلي أو التغيّر السنوي للمؤشر أولًا، ثم اسألني «وش تنصح أراجع؟»."
                            if language == "ar" else
                            "Ask for an observed count or annual change first, then ask what to review.")
                    result = decision_loop.AgentResult(status="needs_clarification",
                                                       missing_fields=("target", "year"))
                    return builder.Answer(text, language, QuestionTurn(None, result))
                fields = Fields("review_change", previous.target, previous.year)
                return self._complete(question, _Pending(fields, None, language), primary_kpis)
            why = change_questions.resolve(question, previous)
            if why is not None:
                fields, proposed = why
                if fields.target is None and proposed is None:
                    text = ("أقدر أشرح التغيّر بين سنتين متتاليتين. أي سنة تقصد؟ "
                            "وهل تقصد كوادر مراكز الرعاية الأولية التابعة لوزارة الصحة أو المنوّمين في مستشفيات المملكة؟"
                            if language == "ar" else
                            "I can explain a change between consecutive years. Which year and measure "
                            "do you mean, Saudi hospital inpatients or Ministry of Health primary care staff?")
                    result = decision_loop.AgentResult(status="needs_clarification", missing_fields=("target", "year"))
                    return builder.Answer(text, language, QuestionTurn(None, result))
                return self._complete(question, _Pending(fields, proposed, language), primary_kpis)
            if (pending and pending.fields.intent == "explain_change"
                    and pending.proposed == "total_workforce" and change_questions.restates_staff(question)):
                return self._complete(question, pending, primary_kpis)
            chat = dialogue.respond(question, ar=language == "ar")
            if chat is not None:
                if chat.keep_pending:
                    self._pending = pending
                turn = QuestionTurn(None, decision_loop.AgentResult(status="chat"))
                return builder.Answer(chat.text, language, turn, generated=chat.generated)
            answer = builder.answer_question(question, primary_kpis=primary_kpis)
            # A request for a label definition neither confirms nor replaces a pending question.
            if answer.turn.result.status == "explained":
                self._pending, self.observed = pending, previous
            else:
                self._pending = _pending(question, answer)
            return answer
        if pending is None:
            return _restart(builder._language(question, None))

        fields, proposed = pending.fields, pending.proposed
        if reply.year is not None:
            fields = fields._replace(year=reply.year)
        if reply.confirm and proposed is not None:
            fields = fields._replace(target=proposed)
            proposed = None

        return self._complete(question, _Pending(fields, proposed, pending.language), primary_kpis)

    def _scenario(self, question: str, scenario: scenario_questions.WhatIf,
                  language: builder.Language, primary_kpis: dict[str, pd.DataFrame] | None) -> builder.Answer:
        base = scenario.baseline
        if base is None or scenario.basis_points is None:
            if scenario.basis_points is None:
                missing = ("basis_points",)
                text = ("حدّد زيادة أو انخفاضًا بنسبة واحدة، بمنزلتين عشريتين كحد أقصى. "
                        "أقصى انخفاض هو 100%. اعرض العدد الفعلي ثم جرّب «لو زاد العدد 5%؟»."
                        if language == "ar" else
                        "Give one increase or decrease with up to two decimal places. "
                        "A decrease can be at most 100%. Ask for the actual count, then try "
                        "“What if it rose by 5%?”")
            else:
                missing = ("target", "year")
                text = ("اعرض أولًا العدد الفعلي للسنة المطلوبة، ثم اسأل عن النسبة. أقدر أحسبها لإجمالي "
                        "العاملين في مراكز الرعاية الأولية التابعة لوزارة الصحة أو إجمالي المنوّمين في مستشفيات المملكة."
                        if language == "ar" else
                        "Ask for an actual count for a specific year first, then apply a percentage. "
                        "Choose total staff at Ministry of Health primary care centers or total inpatients "
                        "across Saudi hospitals.")
            result = decision_loop.AgentResult(status="needs_clarification", missing_fields=missing)
            return builder.Answer(text, language, QuestionTurn(None, result))
        result = decision_loop.run_agent(intent="what_if", target=base.target, year=base.year,
                                         basis_points=scenario.basis_points, primary_kpis=primary_kpis)
        turn = QuestionTurn(None, result)
        return builder.Answer(builder.format_answer(question, turn, language=language), language, turn)

    def _complete(self, question: str, pending: _Pending,
                  primary_kpis: dict[str, pd.DataFrame] | None) -> builder.Answer:
        fields, proposed = pending.fields, pending.proposed
        # Incomplete requests stop inside the loop before accessing any data.
        # A deterministic reply has no model output to report in turn.parsed.
        result = decision_loop.run_agent(**fields._asdict(), primary_kpis=primary_kpis)
        turn = QuestionTurn(None, result)
        if result.status == "needs_clarification":
            self._pending = pending
            text = builder.clarification_prompt(
                result.missing_fields, fields.year, proposed, ar=pending.language == "ar"
            )
        else:
            text = builder.format_answer(question, turn, language=pending.language)
        return builder.Answer(text, pending.language, turn)
