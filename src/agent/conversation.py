"""Short replies to one pending annual question. Create one session per chat."""

from dataclasses import dataclass
import re

import pandas as pd

from src.agent import answer_builder as builder
from src.agent import decision_loop
from src.agent.contracts import Target
from src.agent.intent_parser import Fields, QuestionTurn


_YES = frozenset({"yes", "yeah", "نعم", "اي", "إي", "ايه", "إيه", "صحيح"})
_NO = frozenset({"no", "cancel", "لا", "إلغاء", "الغاء"})
_SHORT_REPLIES = _YES | _NO
# Re-ask on these slips. A spelling correction must never confirm a scope.
_UNCLEAR_REPLIES = frozenset({"نعن", "نعمم", "لاا", "yse", "yess", "noo"})


@dataclass(frozen=True, slots=True)
class _Pending:
    fields: Fields
    proposed: Target | None
    language: builder.Language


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
    """Hold checked fields only while awaiting a scope confirmation or year.

    A new question supersedes the pending request. No question text, model
    output, KPI tables or previous answers are stored across calls.
    """

    def __init__(self) -> None:
        self._pending: _Pending | None = None

    def reset(self) -> None:
        self._pending = None

    def ask(self, question: str, *,
            primary_kpis: dict[str, pd.DataFrame] | None = None) -> builder.Answer:
        if not isinstance(question, str):
            raise TypeError("Expected a question string.")
        token = question.strip().casefold().rstrip(".!؟?،,").strip()
        pending = self._pending
        self.reset()
        if pending is not None and token in _UNCLEAR_REPLIES:
            token = ""
        # Never append free text or a changed subject to a previous request.
        if token and token not in _SHORT_REPLIES and not re.fullmatch(r"[+\-\d.,/،\s]+", token):
            answer = builder.answer_question(question, primary_kpis=primary_kpis)
            self._pending = _pending(question, answer)
            return answer
        if pending is None:
            return _restart(builder._language(question, None))
        if token in _NO:
            return _restart(pending.language)

        fields, proposed = pending.fields, pending.proposed
        if token in _YES and proposed is not None:
            fields = fields._replace(target=proposed)
            proposed = None
        elif fields.year is None and re.fullmatch(r"\d{4}", token) and int(token) >= 1000:
            fields = fields._replace(year=int(token))

        # Incomplete requests stop inside the loop before accessing any data.
        # A deterministic reply has no model output to report in turn.parsed.
        result = decision_loop.run_agent(**fields._asdict(), primary_kpis=primary_kpis)
        turn = QuestionTurn(None, result)
        if result.status == "needs_clarification":
            self._pending = _Pending(fields, proposed, pending.language)
            text = builder.clarification_prompt(
                result.missing_fields, fields.year, proposed, ar=pending.language == "ar"
            )
        else:
            text = builder.format_answer(question, turn, language=pending.language)
        return builder.Answer(text, pending.language, turn)
