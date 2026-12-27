"""Offline checks for bounded follow-ups. No LM Studio or SQL connection."""

import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

from src.agent import decision_loop, intent_parser
from src.agent.conversation import AgentSession


IP = "total_inpatients"
WF = "total_workforce"
STAFF = "توقّع لي عدد موظفي مراكز الرعاية الصحية الأولية لعام ٢٠٢٩."
PATIENTS = "كم عدد المنومين بمستشفيات المملكة؟"


def reply(intent, target, year):
    return json.dumps(dict(intent=intent, target=target, year=year)), 0.1, 0


class TestConversation(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.snapshot = runpy.run_path(str(Path(__file__).with_name("test_answer_builder.py")))["snapshot"]()

    def setUp(self):
        self.chat = AgentSession()
        model = patch.object(intent_parser, "_ask")
        loader = patch.object(decision_loop, "_load_data", side_effect=AssertionError)
        self.model = model.start()
        self.addCleanup(model.stop)
        self.load = loader.start()
        self.addCleanup(loader.stop)
        self.addCleanup(self.load.assert_not_called)

    def ask(self, text):
        return self.chat.ask(text, primary_kpis=self.snapshot)

    def assert_waiting(self, answer):
        self.assertEqual(answer.turn.result.status, "needs_clarification", answer.text)
        self.assertFalse(answer.turn.result.trace)

    def test_arabic_confirmation_keeps_year_and_horizon(self):
        self.model.return_value = reply("forecast", WF, 2029)
        first = self.ask(STAFF)
        self.assert_waiting(first)
        self.assertIsNone(first.turn.parsed.checked.target)
        self.assertIn("وزارة الصحة", first.text)
        answer = self.ask("نعم")
        result = answer.turn.result
        self.assertIsNone(answer.turn.parsed)
        self.assertEqual(result.status, "unavailable")
        self.assertEqual(result.forecast.request.target, WF)
        self.assertEqual(result.forecast.request.year, 2029)
        self.assertIsNone(result.forecast.value)
        self.assertIn("2025", answer.text)
        self.assertNotIn("44,666", answer.text)
        self.assert_waiting(self.ask("نعم"))
        self.model.assert_called_once_with(STAFF)

    def test_bare_year_keeps_arabic_and_cannot_be_replayed(self):
        self.model.return_value = reply("actual", IP, None)
        self.assert_waiting(self.ask(PATIENTS))
        answer = self.ask("٢٠٢٤")
        self.assertEqual(answer.language, "ar")
        self.assertIn("المنوّمين", answer.text)
        self.assertEqual(answer.turn.result.actual.value, 3630334)
        self.assert_waiting(self.ask("2023"))
        self.model.assert_called_once_with(PATIENTS)

    def test_english_year_does_not_substitute_an_estimate(self):
        self.model.return_value = reply("actual", IP, None)
        self.assert_waiting(self.ask("What is the inpatient count across Saudi hospitals?"))
        answer = self.ask("٢٠٢٥")
        self.assertEqual(answer.language, "en")
        self.assertEqual(answer.turn.result.status, "unavailable")
        self.assertIsNone(answer.turn.result.forecast)
        self.assertIn("No observed value", answer.text)
        self.model.assert_called_once()

    def test_two_missing_fields_in_either_order(self):
        self.model.return_value = reply("actual", None, None)
        for first, second, missing in (("YES.", "2024", "year"), ("2024", "yes", "target")):
            with self.subTest(first=first):
                self.assert_waiting(self.ask("How many employees are there?"))
                question = self.ask(first)
                self.assert_waiting(question)
                self.assertEqual(question.turn.result.missing_fields, (missing,))
                if missing == "target":
                    self.assertIn("2024", question.text)
                    self.assertIn("Ministry of Health", question.text)
                answer = self.ask(second)
                self.assertEqual(answer.turn.result.actual.value, 41199)
                self.assertIn("workforce_detail.csv", answer.text)
        self.assertEqual(self.model.call_count, 2)

    def test_short_reply_preserves_the_requested_operation(self):
        for intent, question, status, route in (
            ("year_over_year", "Saudi hospital inpatient year-over-year change?",
             "observed", ("get_year_over_year",)),
            ("compare_next_year", "Compare actual Saudi inpatients to the next year's forecast.",
             "compared", ("get_actual", "get_forecast", "compare_actual_to_forecast")),
        ):
            with self.subTest(intent=intent):
                self.model.return_value = reply(intent, IP, None)
                self.assert_waiting(self.ask(question))
                result = self.ask("2024").turn.result
                self.assertEqual(result.status, status)
                self.assertEqual(tuple(step.tool for step in result.trace), route)
        self.assertEqual(self.model.call_count, 2)

    def test_same_scope_after_spelling_and_dialect_changes(self):
        clean = "وش كان اجمالي الموظفين بمراكز الرعايه الصحيه الاوليه التابعه لوزارة الصحه سنه ٢٠٢٤؟"
        typo = clean.replace("لوزارة", "لوزراة")
        self.assertEqual(intent_parser._wording(typo), clean)
        questions = (
            clean, typo,
            "كم واحد كان يشتغل بمراكز الرعاية الصحية الأولية التابعة لوزارة الصحة سنة 2024؟",
            "كم شخص يعمل في مراكز الرعاية الأولية بوزراة الصحة عام ٢٠٢٤؟",
            "وش كان عدد اللي يشتغلون في مراكز الرعاية الأولية التابعة لوزارة الصحة سنة ٢٠٢٤؟",
            "How many people worked at Ministry of Health primary care centers in 2024?",
        )
        self.model.return_value = reply("actual", WF, 2024)
        for number, question in enumerate(questions, 1):
            with self.subTest(question=question):
                answer = self.ask(question)
                self.assertEqual(answer.turn.parsed.checked, ("actual", WF, 2024))
                self.assertEqual(answer.turn.result.actual.value, 41199)
                self.assertIn("workforce_detail.csv", answer.text)
                self.assertEqual(self.model.call_count, number)
                self.assertEqual(self.model.call_args.args[0], intent_parser._wording(question))

    def test_model_receives_only_the_corrected_words(self):
        self.model.return_value = reply("actual", WF, 2024)
        self.ask("كم واحد كان يشتغل بمراكز الرعاية الأولية التابعة لوزراة الصحة سنة ٢٠٢٤؟")
        self.model.assert_called_once_with(
            "كم موظف كان يشتغل بمراكز الرعاية الأولية التابعة لوزارة الصحة سنة ٢٠٢٤؟"
        )
        for question in (
            "كم شخص عمل فحص في مراكز الرعاية الأولية لوزارة الصحة عام 2024؟",
            "كم ساعة كان يشتغل في ٢٠٢٤؟",
            "كم جهاز كان يشتغل في مراكز الرعاية الأولية؟",
            "كم واحد ما كان يشتغل في 2024؟",
            "كم عدد موظفي وزراة التعليم في 2024؟",
            "How many hours did people work at MoH primary care centers in 2024?",
        ):
            self.assertEqual(intent_parser._wording(question), question)

    def test_missing_model_target_still_needs_confirmation(self):
        self.model.return_value = reply("actual", None, 2024)
        answer = self.ask("كم واحد كان يشتغل بمراكز الرعاية الصحية الأولية التابعة لوزارة الصحة سنة 2024؟")
        self.assert_waiting(answer)
        self.assertIn("وزارة الصحة", answer.text)
        self.assertNotIn("المنوّمين", answer.text)
        self.assertIsNone(answer.turn.parsed.checked.target)
        self.assertEqual(self.ask("نعم").turn.result.actual.value, 41199)
        self.model.assert_called_once()

    def test_missing_employer_or_facility_is_not_repaired(self):
        self.model.return_value = reply("actual", WF, 2024)
        for question in (
            "كم واحد كان يشتغل بمراكز الرعاية الأولية عام ٢٠٢٤؟",
            "كم شخص يعمل في وزراة الصحة في ٢٠٢٤؟",
            "How many people worked at primary care centers in 2024?",
        ):
            with self.subTest(question=question):
                answer = self.ask(question)
                self.assert_waiting(answer)
                self.assertEqual(answer.turn.parsed.checked, ("actual", None, 2024))
                self.assertNotIn("المنوّمين", answer.text)
                self.assertNotIn("inpatients", answer.text)

    def test_private_negated_and_mixed_scopes_cannot_be_confirmed(self):
        self.model.return_value = reply("actual", WF, 2024)
        for question in (
            "كم واحد يعمل بمراكز الرعاية الصحية الأولية الخاصة عام 2024؟",
            "كم واحد كان يشتغل بمراكز الرعاية الأولية غير التابعة لوزراة الصحة في 2024؟",
            "كم واحد يشتغل في مراكز الرعاية الأولية التابعة لوزارة الصحة وكم عدد المنومين في 2024؟",
            "How many people worked at primary care centers not operated by MoH in 2024?",
        ):
            with self.subTest(question=question):
                self.assert_waiting(self.ask(question))
                self.assert_waiting(self.ask("yes"))

    def test_new_wording_cannot_resolve_an_invalid_year_or_nonhuman_subject(self):
        self.model.return_value = reply("actual", WF, 2024)
        for question, expected in (
            ("كم شخص كان يشتغل بمراكز الرعاية الأولية لوزارة الصحة عام ٢٠٢؟", ("actual", WF, None)),
            ("كم واحد يشتغل بمراكز الرعاية الأولية لوزراة الصحة عام 2023؟", ("actual", WF, None)),
            ("كم جهاز كان يشتغل في مراكز الرعاية الأولية لوزارة الصحة سنة 2024؟", ("actual", None, 2024)),
        ):
            with self.subTest(question=question):
                answer = self.ask(question)
                self.assert_waiting(answer)
                self.assertEqual(answer.turn.parsed.checked, expected)

    def test_unclear_confirmation_preserves_the_question_without_approving_it(self):
        self.model.return_value = reply("actual", WF, 2024)
        first = self.ask("كم واحد كان يشتغل بمراكز الرعاية الأولية في 2024؟")
        self.assert_waiting(first)
        for slip in ("نعن", "yse", "لاا"):
            answer = self.ask(slip)
            self.assert_waiting(answer)
            self.assertEqual(answer.text, first.text)
        self.assertEqual(self.ask("نعم").turn.result.actual.value, 41199)
        self.model.assert_called_once()

    def test_confirmations_keep_or_explicitly_correct_the_year(self):
        ar = "كم واحد كان يشتغل بمراكز الرعاية الأولية في 2024؟"
        en = "How many employees worked at primary care centers in 2024?"
        for question, text, year, count in (
            (ar, "إيه", 2024, 41199),
            (ar, "yes", 2024, 41199),
            (ar, "إيه بالضبط", 2024, 41199),
            (ar, "إيه بس أقصد 2023", 2023, 45084),
            (ar, "ايه، بس اقصد سنة ٢٠٢٢", 2022, 48637),
            (ar, "إيه بالضبط، بس أقصد ٢٠٢٣", 2023, 45084),
            (en, "YES, exactly!", 2024, 41199),
            (en, "Yes, but I meant 2023.", 2023, 45084),
        ):
            with self.subTest(text=text):
                self.model.reset_mock()
                self.model.return_value = reply("actual", WF, 2024)
                first = self.ask(question)
                self.assert_waiting(first)
                answer = self.ask(text)
                self.model.assert_called_once()
                self.assertIsNone(answer.turn.parsed)
                self.assertEqual(answer.language, first.language)
                self.assertEqual(answer.turn.result.status, "observed")
                actual = answer.turn.result.actual
                self.assertEqual((actual.request.target, actual.request.year, actual.value),
                                 (WF, year, count))

    def test_correcting_only_the_year_keeps_scope_unconfirmed(self):
        self.model.return_value = reply("actual", WF, 2024)
        self.assert_waiting(self.ask("كم موظف بمراكز الرعاية الأولية في 2024؟"))
        for correction, year in (("أقصد ٢٠٢٢", 2022), ("I meant 2023", 2023)):
            answer = self.ask(correction)
            self.assert_waiting(answer)
            self.assertEqual(answer.turn.result.missing_fields, ("target",))
            self.assertIn(str(year), answer.text)
        self.assertEqual(self.ask("إيه بالضبط").turn.result.actual.value, 45084)
        self.model.assert_called_once()

    def test_invalid_correction_never_confirms_the_old_year(self):
        self.model.return_value = reply("actual", WF, 2024)
        first = self.ask("How many employees worked at primary care centers in 2024?")
        self.assert_waiting(first)
        for year in ("23", "0000", "-2023", "2023/2024", "2023 2024", "٢٠٢٣.٥"):
            with self.subTest(year=year):
                answer = self.ask("Yes, but I meant " + year)
                self.assert_waiting(answer)
                self.assertEqual(answer.text, first.text)
        self.assertEqual(self.ask("yes").turn.result.actual.value, 41199)
        self.model.assert_called_once()

    def test_compound_replies_need_a_pending_request_and_cannot_be_replayed(self):
        self.model.return_value = reply("forecast", WF, 2029)
        self.assert_waiting(self.ask("إيه بس أقصد 2023"))
        self.model.assert_not_called()
        self.assert_waiting(self.ask(STAFF))
        result = self.ask("إيه بس أقصد عام ٢٠٢٥").turn.result
        self.assertEqual(result.status, "forecasted")
        self.assertEqual(result.forecast.request.year, 2025)
        self.assertIsNone(result.actual)
        self.assert_waiting(self.ask("Yes, exactly"))
        self.model.assert_called_once()

    def test_affirmative_prefix_does_not_override_a_change_of_subject(self):
        question = "كم موظف بمراكز الرعاية الأولية في 2024؟"
        self.model.return_value = reply("actual", WF, 2024)
        for change in ("إيه بس أقصد القطاع الخاص", "إيه بس أقصد 2023 للقطاع الخاص"):
            with self.subTest(change=change):
                self.model.reset_mock()
                self.assert_waiting(self.ask(question))
                self.assert_waiting(self.ask(change))
                self.model.assert_called_with(change)
                self.assert_waiting(self.ask("إيه بالضبط"))
                self.assertEqual(self.model.call_count, 2)
        self.model.side_effect = [reply("actual", WF, 2024), reply("actual", IP, 2023)]
        self.assert_waiting(self.ask(question))
        answer = self.ask("Yes, exactly. How many inpatients were in Saudi hospitals in 2023?")
        self.assertEqual(answer.turn.result.actual.request.target, IP)
        self.assertEqual(answer.turn.result.actual.value, 3831824)

    def test_cancel_and_reset_clear_the_pending_request(self):
        self.model.return_value = reply("forecast", WF, 2029)
        for action in ("لا", "no", "reset"):
            self.assert_waiting(self.ask(STAFF))
            if action == "reset":
                self.chat.reset()
            else:
                self.assert_waiting(self.ask(action))
            self.assert_waiting(self.ask("نعم"))
        self.assertEqual(self.model.call_count, 3)

    def test_yes_cannot_select_between_choices_or_approve_an_unsupported_measure(self):
        for question in ("Give me a forecast for 2025.",
                         "How many private healthcare employees were there in 2025?",
                         "How many staff and inpatients were there in Saudi hospitals in 2025?"):
            with self.subTest(question=question):
                self.model.return_value = reply("forecast", None, 2025)
                self.assert_waiting(self.ask(question))
                self.assert_waiting(self.ask("yes"))
        self.assertEqual(self.model.call_count, 3)

    def test_sessions_do_not_share_pending_requests(self):
        self.model.return_value = reply("actual", IP, None)
        self.assert_waiting(self.ask(PATIENTS))
        self.assert_waiting(AgentSession().ask("2024", primary_kpis=self.snapshot))
        self.assertEqual(self.ask("2024").turn.result.actual.value, 3630334)
        self.model.assert_called_once()

    def test_new_question_replaces_the_previous_one(self):
        self.model.side_effect = [reply("forecast", WF, 2029), reply("actual", IP, 2024)]
        self.assert_waiting(self.ask(STAFF))
        answer = self.ask("How many inpatients were recorded across Saudi hospitals in 2024?")
        self.assertEqual(answer.language, "en")
        self.assertEqual(answer.turn.result.actual.request.target, IP)
        self.assertEqual(answer.turn.result.actual.value, 3630334)
        self.assert_waiting(self.ask("yes"))
        self.assertEqual(self.model.call_count, 2)

    def test_invalid_reply_cannot_supply_a_year(self):
        self.model.return_value = reply("actual", IP, None)
        self.assert_waiting(self.ask(PATIENTS))
        for bad in ("", "نعم", "0000", "0001", "24", "-2024", "2024/2025"):
            self.assert_waiting(self.ask(bad))
        self.assertEqual(self.ask("2024").turn.result.actual.value, 3630334)
        self.model.assert_called_once()

    def test_model_failure_discards_prior_context(self):
        self.model.side_effect = [reply("actual", IP, None), intent_parser.ModelUnavailable()]
        self.assert_waiting(self.ask(PATIENTS))
        self.assertEqual(self.ask("Forecast staffing in 2025").turn.result.status, "error")
        self.assert_waiting(self.ask("2024"))
        self.assertEqual(self.model.call_count, 2)

    def test_forecast_horizon_follows_new_data(self):
        data = {k: v.assign(year=v["year"] + 2) for k, v in self.snapshot.items()}
        self.model.return_value = reply("forecast", None, 2027)
        first = self.chat.ask("Predict staffing at primary care centers for 2027.", primary_kpis=data)
        self.assert_waiting(first)
        answer = self.chat.ask("Yes", primary_kpis=data)
        self.assertEqual(answer.turn.result.status, "forecasted")
        self.assertEqual(answer.turn.result.forecast.history_end_year, 2026)
        self.assertEqual(answer.turn.result.forecast.request.year, 2027)
        self.assertIn("2027", answer.text)
        self.model.assert_called_once()


if __name__ == "__main__":
    unittest.main()
