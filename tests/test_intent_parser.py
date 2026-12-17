"""Offline tests for local extraction, safety checks and handoff to the agent."""
import json
import unittest
from unittest.mock import patch

from src.agent import decision_loop as loop, intent_parser as parser


IP = "total_inpatients"
WF = "total_workforce"


def _reply(intent, target, year):
    return json.dumps(dict(intent=intent, target=target, year=year))


def _response(answer):
    return {
        "model_instance_id": parser.MODEL,
        "output": [{"type": "message", "content": answer}],
        "stats": {"reasoning_output_tokens": 0},
    }


class TestIntentParser(unittest.TestCase):
    def setUp(self):
        network = patch.object(parser, "HTTPConnection")
        self.http = network.start()
        self.addCleanup(network.stop)
        self.server = self.http.return_value.getresponse.return_value
        self.server.status = 200
        db = patch.object(loop, "_load_data", side_effect=AssertionError)
        self.db = db.start()
        self.addCleanup(db.stop)

    def set_reply(self, message):
        self.server.read.return_value = json.dumps(message).encode()

    def tearDown(self):
        self.db.assert_not_called()

    def test_model_receives_only_one_question_and_no_tools(self):
        question = "عطني توقعات عدد المنومين بمستشفيات المملكة لعام ٢٠٢٥."
        self.set_reply(_response(_reply("forecast", IP, 2025)))
        snapshot = {}
        with patch.object(loop, "run_agent", return_value=loop.AgentResult(status="unavailable")) as run:
            turn = parser.run_question(question, primary_kpis=snapshot)
            run.assert_called_once_with(intent="forecast", target=IP, year=2025, primary_kpis=snapshot)
            self.assertIs(run.call_args.kwargs["primary_kpis"], snapshot)
        self.assertEqual(turn.parsed.raw, turn.parsed.checked)
        self.http.assert_called_once_with("127.0.0.1", 1234, timeout=60)
        method, endpoint, body, _ = self.http.return_value.request.call_args.args
        self.assertEqual((method, endpoint), ("POST", "/api/v1/chat"))
        self.assertEqual(json.loads(body), {
            "model": parser.MODEL, "system_prompt": parser.SYSTEM_PROMPT, "input": question,
            "temperature": 0, "max_output_tokens": 128, "reasoning": "off",
            "integrations": [], "store": False, "stream": False,
        })
        self.http.return_value.close.assert_called_once_with()

    def test_missing_inpatient_target_is_not_invented(self):
        self.set_reply(_response(_reply("forecast", None, 2025)))
        result = parser.run_question("عطني توقعات عدد المنومين بمستشفيات المملكة لعام ٢٠٢٥.").result
        self.assertEqual((result.status, result.missing_fields, result.trace),
                         ("needs_clarification", ("target",), ()))

    def test_grounded_fields_survive(self):
        for question, fields in (
            ("كم العدد الفعلي للمنومين بمستشفيات السعودية في ٢٠٢٥؟", ("actual", IP, 2025)),
            ("قارن تقدير ٢٠٣١ للعاملين بمراكز الرعاية الأولية لوزارة الصحة بفعلي ٢٠٣٠.",
             ("compare_next_year", WF, 2030)),
            ("كم عدد موظفي مراكز الرّعاية الصحيّة الأوليّة بوزارة الصحة لعام ٢٠٣٢؟",
             ("actual", WF, 2032)),
            ("Saudi hospital inpatient count in 2030 compared with 2029?", ("year_over_year", IP, 2030)),
            ("Forecast staffing in MoH primary healthcare centres for 2035.", ("forecast", WF, 2035)),
        ):
            with self.subTest(question=question):
                self.set_reply(_response(_reply(*fields)))
                self.assertEqual(parser.parse_question(question).checked, fields)

    def test_scope_cannot_be_invented(self):
        for question, target in (
            ("في ٢٠٢٢، وش كان إجمالي عدد الموظفين؟", WF),
            ("كم عدد موظفي وزارة الصحة في 2022؟", WF),
            ("What was the staff headcount of primary care centers in 2022?", WF),
            ("2022 staff of primary care centres not operated by MoH?", WF),
            ("معدل الدخول لكل ١٠٠ شخص في مستشفيات السعودية ٢٠٢٢", IP),
            ("What were the Saudi hospital discharges in 2022?", IP),
            ("كم عدد المنومين في مستشفيات وزارة الصحة السعودية في ٢٠٢٢؟", IP),
            ("Saudi private hospital inpatient total in 2022?", IP),
            ("How many inpatients and staff in Saudi hospitals in 2022?", IP),
        ):
            with self.subTest(question=question):
                self.set_reply(_response(_reply("actual", target, 2022)))
                turn = parser.run_question(question)
                self.assertEqual(turn.parsed.checked, ("actual", None, 2022))
                self.assertEqual((turn.result.status, turn.result.trace), ("needs_clarification", ()))

    def test_year_must_match_the_question(self):
        for question, intent, year in (
            ("كم عدد المنومين بمستشفيات المملكة؟", "actual", 2024),
            ("Forecast inpatients in Saudi hospitals in 2029.", "forecast", 2025),
            ("Saudi inpatient count 2022 vs 2024?", "year_over_year", 2024),
            ("Saudi inpatient count 2022 vs 2023?", "year_over_year", 2022),
            ("Compare Saudi inpatients in 2024 to the forecast for 2025.", "compare_next_year", 2025),
        ):
            with self.subTest(question=question):
                self.set_reply(_response(_reply(intent, IP, year)))
                turn = parser.run_question(question)
                self.assertEqual(turn.parsed.checked, (intent, IP, None))
                self.assertEqual(turn.result.trace, ())

    def test_no_input_no_api_call(self):
        turn = parser.run_question("   ")
        self.assertEqual(turn.result.status, "needs_clarification")
        self.assertEqual(turn.result.trace, ())
        self.http.assert_not_called()

    def test_bad_messages_never_reach_loop(self):
        for text in (
            "not JSON", "[]", "{}", _reply("forecast", "discharges", 2021),
            _reply("run_sql", IP, 2024), _reply("actual", IP, True),
            _reply("actual", IP, "2024"), _reply("actual", IP, -1),
            _reply("actual", IP, 2024.0), _reply("actual", IP, 0),
            '{"intent":"actual","target":null,"year":2021,"year":2022}',
            '{"intent":"actual","target":null,"year":2021,"extra":true}',
        ):
            with self.subTest(text=text), patch.object(loop, "run_agent") as run:
                self.set_reply(_response(text))
                turn = parser.run_question("Show the Saudi inpatient total in 2024.")
                self.assertIsNone(turn.parsed)
                self.assertEqual(turn.result.status, "error")
                run.assert_not_called()

    def test_untrusted_api_envelope_is_rejected(self):
        envelope = _response(_reply("actual", IP, 2024))
        for edit in ({"model_instance_id": "other"}, {"output": []},
                     {"output": [{"type": "tool_call"}]}, {"output": envelope["output"] * 2}):
            with self.subTest(edit=edit), patch.object(loop, "run_agent") as run:
                self.set_reply({**envelope, **edit})
                result = parser.run_question("Saudi inpatient count 2024").result
                self.assertEqual((result.status, result.trace), ("error", ()))
                run.assert_not_called()

    def test_server_errors_are_sanitized(self):
        with patch.object(loop, "run_agent") as run:
            self.server.status = 503
            self.assertEqual(parser.run_question("count").result.reason, "Local model unavailable.")
            self.http.return_value.request.side_effect = ConnectionRefusedError("private details")
            turn = parser.run_question("count")
            self.assertEqual((turn.result.status, turn.result.reason), ("error", "Local model unavailable."))
            self.http.return_value.close.assert_called()
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
