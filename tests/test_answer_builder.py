"""Offline regression tests for bilingual rendering. No model or live SQL."""
from dataclasses import replace
import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

from src.agent import answer_builder as builder
from src.agent import decision_loop as loop
from src.agent import intent_parser as parser
from src.agent.forecasting_tool import compare_actual_to_forecast
from src.analytics.metrics import calculate_yoy_growth


IP = "total_inpatients"
WF = "total_workforce"


def snapshot():
    sample = runpy.run_path(str(Path(__file__).with_name("test_forecasting.py")))
    data = sample["_primary_kpis"]()
    for name, target, change in (("inpatients_annual", IP, "inpatients_yoy_pct"),
                                  ("phc_workforce_annual", WF, "workforce_yoy_pct")):
        table = data[name]
        table[change] = calculate_yoy_growth(table.set_index("year")[target]).to_numpy()
    return data


def render(result, lang="en"):
    turn = parser.QuestionTurn(None, result)
    return builder.format_answer("", turn, language=lang)


class TestAnswerBuilder(unittest.TestCase):
    def setUp(self):
        block_db = patch.object(loop, "_load_data", side_effect=AssertionError)
        block_network = patch.object(parser, "HTTPConnection", side_effect=AssertionError)
        self.load = block_db.start()
        self.http = block_network.start()
        self.addCleanup(block_db.stop)
        self.addCleanup(block_network.stop)
        self.tables = snapshot()

    def tearDown(self):
        self.load.assert_not_called()
        self.http.assert_not_called()

    def result(self, intent="actual", target=IP, year=2024):
        return loop.run_agent(intent=intent, target=target, year=year, primary_kpis=self.tables)

    def ask(self, question, fields):
        body = json.dumps(dict(zip(parser.Fields._fields, fields)))
        with patch.object(parser, "_ask", return_value=(body, 1.0, 0)) as model:
            answer = builder.answer_question(question, primary_kpis=self.tables)
        model.assert_called_once_with(question)
        return answer

    def test_one_model_call_and_reusable_turn(self):
        q = "قارن عدد المنومين في مستشفيات المملكة عام ٢٠٢٤ بتقدير العام التالي."
        answer = self.ask(q, ("compare_next_year", IP, 2024))
        self.assertEqual(answer.language, "ar")
        self.assertEqual(answer.turn.result.forecast.value, 3482650.8125)
        with patch.object(parser, "run_question", side_effect=AssertionError):
            en = builder.format_answer(q, answer.turn, language="en")
        for text in (en, answer.text):
            for token in ("2024", "2025", "3,630,334", "3,482,651", "147,683", "4.07%"):
                self.assertIn(token, text)
            self.assertEqual(text.count("inpatients_total.csv"), 1)
            self.assertNotIn("3482650.8125", text)
        self.assertIn("أقل", answer.text)
        self.assertIn("الاستكشافي", answer.text)
        self.assertIn("below", en)
        self.assertIn("exploratory", en)

    def test_actual_workforce_scope_and_english_with_arabic_digits(self):
        answer = self.ask("How many staff worked at MoH primary care centers in ٢٠٢٤?",
                          ("actual", WF, 2024))
        self.assertEqual(answer.language, "en")
        for term in ("41,199", "Ministry of Health", "primary care centers", "workforce_detail.csv"):
            self.assertIn(term, answer.text)
        self.assertNotIn("forecast", answer.text.lower())

    def test_increase_and_decrease_use_tool_percentages(self):
        for target, expected, direction in ((IP, "5.26%", "fell"), (WF, "8.62%", "fell")):
            reply = render(self.result("year_over_year", target))
            self.assertIn(expected, reply)
            self.assertIn(direction, reply)
            self.assertIn("2023", reply)
            self.assertIn("2024", reply)
        result = self.result("year_over_year")
        change = replace(result.year_over_year, yoy_pct=-4.987)
        self.assertIn("4.99%", render(replace(result, year_over_year=change)))
        self.assertIn("rose", render(self.result("year_over_year", IP, 2023)))

    def test_increasing_comparison(self):
        text = render(self.result("compare_next_year", WF))
        for expected in ("41,199", "44,666", "3,467", "8.41%", "above", "historical mean"):
            self.assertIn(expected, text)

    def test_comparison_leads_with_the_signed_difference_in_both_languages(self):
        for target, amount, rate, ar, en in (
            (IP, "147,683", "4.07%", "أقل", "below"),
            (WF, "3,467", "8.41%", "أعلى", "above"),
        ):
            result = self.result("compare_next_year", target)
            for language, direction in (("ar", ar), ("en", en)):
                with self.subTest(target=target, language=language):
                    line, counts, note, source = render(result, language).splitlines()
                    for token in ("2024", "2025", direction, amount, rate):
                        self.assertIn(token, line)
                    self.assertIn(f"{result.actual.value:,}", counts)
                    self.assertIn(f"{result.forecast.value:,.0f}", counts)
                    self.assertIn("2024", note)
                    self.assertIn(result.actual.evidence.source_files[0], source)

    def test_comparison_uses_the_years_of_the_current_snapshot(self):
        for table in self.tables.values():
            table["year"] += 2
        result = self.result("compare_next_year", WF, 2026)
        for language in ("ar", "en"):
            text = render(result, language)
            for line in text.splitlines()[:2]:
                self.assertIn("2026", line)
                self.assertIn("2027", line)
            self.assertNotIn("2024", text)
            self.assertNotIn("2025", text)

    def test_ties_and_subunit_changes_are_distinct_before_rounding(self):
        original = self.result("compare_next_year")
        a = original.actual
        for delta, ar, en in ((0, "يساوي", "matches"),
                              (0.25, "أعلى", "above"), (-0.25, "أقل", "below")):
            f = replace(original.forecast, value=a.value + delta)
            result = replace(original, forecast=f, comparison=compare_actual_to_forecast(a, f))
            for language, word in (("ar", ar), ("en", en)):
                with self.subTest(delta=delta, language=language):
                    line = render(result, language).splitlines()[0]
                    self.assertIn(word, line)
                    if delta:
                        self.assertIn("أقل من واحد" if language == "ar" else "less than one", line)
                        self.assertIn("0.01%", line)
                        self.assertNotIn("0.00%", line)
                    else:
                        self.assertNotIn("%", line)

    def test_preview_rejects_incorrect_words_or_numbers_on_a_valid_turn(self):
        path = Path(__file__).resolve().parents[1] / "scripts" / "check_agent_answers.py"
        verify = runpy.run_path(str(path))["verify_text"]
        answer = self.ask("Compare Saudi hospital inpatients in 2024 with next year's forecast.",
                          ("compare_next_year", IP, 2024))
        for language, right, wrong in (("ar", "أقل", "أعلى"), ("en", "below", "above")):
            text = builder.format_answer("", answer.turn, language=language)
            verify(text, language, answer.turn)
            swapped = text.replace("3,630,334", "{actual}").replace("3,482,651", "3,630,334")
            negation = "لم " if language == "ar" else "not "
            for bad in (text.replace(right, wrong), swapped.replace("{actual}", "3,482,651"),
                        text.replace(negation, ""),
                        text.replace("4.07%", "14.07%"), text.replace("147,683", "147,684")):
                with self.subTest(language=language, bad=bad), self.assertRaises(ValueError):
                    verify(bad, language, answer.turn)

    def test_missing_actual_never_shows_forecast(self):
        for intent in ("actual", "compare_next_year"):
            text = render(self.result(intent, IP, 2025), "ar")
            self.assertIn("لا تتوفر بيانات فعلية", text)
            self.assertIn("2024", text)
            self.assertIn("2025", text)
            self.assertNotIn("3,482,651", text)
            self.assertNotIn("تقدير", text)

    def test_forecast_uses_current_evidence_and_preserves_precision(self):
        answer = self.result("forecast", WF, 2025)
        for text in (render(answer, "ar"), render(answer)):
            for expected in ("2024", "2025", "44,666", "workforce_detail.csv"):
                self.assertIn(expected, text)
        self.assertIn("3 test years", render(answer))
        self.assertIn("independently verified", render(answer))
        self.assertEqual(answer.forecast.value, 44665.8)
        for table in self.tables.values():
            table["year"] += 2
        future = render(self.result("forecast", WF, 2027))
        self.assertIn("2027", future)
        self.assertIn("2026", future)
        self.assertNotIn("2024", future)

    def test_forecast_horizon_and_observed_partial_result(self):
        self.assertIn("only 2025", render(self.result("forecast", IP, 2027)))
        text = render(self.result("compare_next_year", IP, 2023))
        self.assertIn("3,831,824", text)
        self.assertIn("No forecast is available for 2024", text)
        self.assertIn("inpatients_total.csv", text)
        self.assertNotIn("3,482,651", text)

    def test_abstention_keeps_observation_and_never_substitutes_zero(self):
        self.tables["inpatients_annual"] = self.tables["inpatients_annual"].tail(3).copy()
        result = self.result("compare_next_year")
        self.assertEqual(result.status, "abstained")
        result = replace(result, forecast=replace(result.forecast, selected_model="historical_mean"))
        text = render(result)
        for expected in ("3,630,334", "2025", "too few years", "inpatients_total.csv"):
            self.assertIn(expected, text)
        for unexpected in ("historical mean", "about 0", "3,482,651"):
            self.assertNotIn(unexpected, text)
        self.assertIn("امتنع", render(self.result("forecast", IP, 2025), "ar"))

    def test_zero_baseline_and_missing_previous_year(self):
        text = render(self.result("year_over_year", IP, 2020))
        self.assertIn("2,846,773", text)
        self.assertIn("previous year", text)
        data = self.tables["inpatients_annual"]
        data.loc[data.year == 2023, IP] = 0
        self.assertIn("was zero", render(self.result("year_over_year")))
        good = self.result("forecast", IP, 2025)
        zero = replace(self.result().actual, value=0)
        comparison = compare_actual_to_forecast(zero, good.forecast)
        result = loop.AgentResult(status="compared", actual=zero, forecast=good.forecast,
                                  comparison=comparison)
        text = render(result)
        self.assertIn("was zero", text)
        self.assertNotIn("%", text)

    def test_ambiguous_scope_preserves_year_without_filling_target(self):
        answer = self.ask("توقّع لي عدد موظفي مراكز الرعاية الصحية الأولية لعام ٢٠٢٩.",
                          ("forecast", WF, 2029))
        self.assertEqual(answer.turn.parsed.checked, ("forecast", None, 2029))
        self.assertEqual(answer.turn.result.trace, ())
        self.assertIn("2029", answer.text)
        self.assertIn("وزارة الصحة", answer.text)
        self.assertNotIn("ما السنة", answer.text)
        self.assertNotIn(".csv", answer.text)

    def test_unknown_year_and_unsupported_scope(self):
        self.assertEqual(self.ask("كم عدد المنومين بمستشفيات المملكة؟", ("actual", IP, None)).text,
                         "ما السنة المطلوبة؟")
        other = self.ask("What was the private workforce count in 2024?", ("actual", None, 2024))
        self.assertIn("outside", other.text)
        self.assertNotIn("41,199", other.text)

    def test_cross_scope_causation_is_not_inferred(self):
        answer = self.ask("هل انخفاض عدد المنومين سببه تغير عدد موظفي الرعاية الأولية؟",
                          (None, None, None))
        self.assertIn("القطاع", answer.text)
        self.assertIn("سببية", answer.text)
        self.assertEqual(answer.turn.result.trace, ())

    def test_service_errors_are_distinct_and_sanitized(self):
        errors = ("Local model unavailable.", "Invalid model response.",
                  "Could not access the primary data source.", "password=private-value")
        texts = [render(loop.AgentResult(status="error", reason=err)) for err in errors]
        self.assertEqual(len(set(texts)), 4)
        self.assertNotIn("private-value", " ".join(texts))
        partial = loop.AgentResult(status="error", reason="unverified", actual=self.result().actual)
        self.assertIn("3,630,334", render(partial))
        self.assertNotIn("unverified", render(partial))

    def test_invalid_cross_metric_join_is_rejected(self):
        compared = self.result("compare_next_year")
        other = self.result("forecast", WF, 2025).forecast
        bad = replace(compared, forecast=other)
        text = render(bad)
        self.assertIn("could not verify", text)
        self.assertNotIn("%", text)

    def test_invalid_language_rejected_before_access(self):
        with self.assertRaises(ValueError):
            builder.answer_question("example", language="fr")


if __name__ == "__main__":
    unittest.main()
