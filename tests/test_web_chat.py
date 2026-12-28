"""Run against the real ASGI app and agent, with local I/O replaced at the edges."""

import asyncio
import json
from pathlib import Path
import runpy
import unittest
from unittest.mock import patch

import pandas as pd

from app import evidence, main
from src.agent import intent_parser
from src.agent.conversation import AgentSession


IP = "total_inpatients"
WF = "total_workforce"
STAFF = "كم واحد كان يشتغل بمراكز الرعاية الصحية الأولية سنة 2024؟"
INPATIENTS = "How many inpatients were recorded across Saudi hospitals in 2024?"


def raw_tables():
    """Expand the project's test totals into synthetic input rows for KPI validation."""
    primary = runpy.run_path(str(Path(__file__).with_name("test_forecasting.py")))["_primary_kpis"]()
    ward = primary["inpatients_annual"]
    staff = primary["phc_workforce_annual"]
    roles = ("Physicians", "Nurses", "Midwives", "Dentists", "Pharmacists", "Allied health Personnel")
    sectors = ("MoH", "Private Sector", "Other Governmental Sector")
    return {
        "inpatients_total": ward[["year", IP]].assign(unit="count", source_file="inpatients_total.csv"),
        "inpatients_admission_rate": ward[["year", "admissions_per_100"]].assign(
            unit="admissions_per_100_persons", source_file="test_rate.csv"
        ),
        "inpatients_by_sector": pd.DataFrame([
            (r.year, s, r.total_inpatients - 2 if s == "MoH" else 1)
            for r in ward.itertuples() for s in sectors
        ], columns=["year", "sector_name", "inpatient_count"]).assign(
            unit="count", source_file="test_sectors.csv"
        ),
        "phc_workforce": pd.DataFrame([
            (r.year, role, nationality, r.total_workforce - 11 if (role, nationality)
             == ("Physicians", "Saudi") else 1)
            for r in staff.itertuples() for role in roles for nationality in ("Saudi", "Non-Saudi")
        ], columns=["year", "category_name", "nationality_name", "workforce_count"]).assign(
            unit="count", source_file="workforce_detail.csv"
        ),
    }


async def asgi(path, payload, origin):
    """One HTTP exchange without a listener, external network or test-client package."""
    body = json.dumps(payload).encode() if payload is not None else b""
    events = []
    sent = False

    async def receive():
        nonlocal sent
        if not sent:
            sent = True
            return {"type": "http.request", "body": body}
        await asyncio.Event().wait()

    async def send(message):
        events.append(message)

    await main.app({
        "type": "http", "asgi": {"version": "3.0", "spec_version": "2.4"},
        "method": "GET" if payload is None else "POST", "scheme": "http",
        "http_version": "1.1", "path": path, "raw_path": path.encode(), "query_string": b"",
        "headers": [(b"host", b"127.0.0.1:8000"), (b"origin", origin.encode()),
                    (b"content-type", b"application/json")],
        "server": ("127.0.0.1", 8000), "client": ("127.0.0.1", 12345),
    }, receive, send)
    data = b"".join(event.get("body", b"") for event in events)
    return events[0]["status"], data


def request(path, payload=None, origin="http://127.0.0.1:8000"):
    return asyncio.run(asyncio.wait_for(asgi(path, payload, origin), timeout=10))


class TestWebChat(unittest.TestCase):
    def setUp(self):
        self.model = self.enterContext(patch.object(intent_parser, "HTTPConnection"))
        self.loader = self.enterContext(patch.object(evidence, "load_primary_data", return_value=raw_tables()))
        self.enterContext(patch.object(main, "pending", main.PendingChats()))

    def reply(self, intent, target, year):
        response = self.model.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({
            "model_instance_id": intent_parser.MODEL,
            "output": [{"type": "message", "content": json.dumps({
                "intent": intent, "target": target, "year": year,
            })}],
        }).encode()

    def ask(self, question, context=None, status=200, *, reference=None):
        actual, body = request("/api/chat", {"question": question, "context": context, "reference": reference})
        self.assertEqual(actual, status, body)
        return json.loads(body)

    def dialogue(self, kind, text):
        response = self.model.return_value.getresponse.return_value
        response.status = 200
        response.read.return_value = json.dumps({
            "model_instance_id": intent_parser.MODEL,
            "output": [{"type": "message", "content": json.dumps({"kind": kind, "text": text})}],
        }).encode()

    def test_qwen_writes_conversational_replies_in_both_languages(self):
        cases = (
            ("السلام عليكم", "greeting", "وعليكم السلام، حيّاك الله!"),
            ("من انت", "identity", "أنا مساعدك لتحليل البيانات الصحية."),
            ("وش تسوي", "help", "أقدر أقارن لك عدد المنوّمين بين سنتين."),
            ("وش وظيفتك؟", "help", "أساعدك تفهم التغيّر السنوي في أعداد العاملين."),
            ("وش وظيفتك؟", "help", "أوضح لك الأرقام وأعرضها بجدول أو رسم."),
            ("كيف أسألك عن التنويم؟", "help", "حدّد السنة واسألني كم شخص تنوّم في مستشفيات المملكة."),
            ("يعطيك العافية", "social", "الله يعافيك!"),
            ("Hello!", "greeting", "Hello! How can I help?"),
            ("Who are you?", "identity", "I’m your local healthcare analytics assistant."),
            ("I'm a bit lost. How do I get started?", "help", "Try asking about hospital inpatients."),
        )
        for question, kind, reply in cases:
            with self.subTest(question=question, reply=reply):
                self.dialogue(kind, reply)
                result = self.ask(question)
                self.assertEqual((result["status"], result["text"]), ("chat", reply))
                self.assertTrue(result["generated"])
                self.assertEqual(result["model"], intent_parser.MODEL)
                self.assertIsNone(result["report"])
                self.assertIsNone(result["context"])
                body = json.loads(self.model.return_value.request.call_args.args[2])
                self.assertEqual(body["input"], question)
                self.assertNotEqual(body["system_prompt"], intent_parser.SYSTEM_PROMPT)
                self.assertFalse(body["store"])
                self.assertEqual(body["integrations"], [])
        self.assertEqual(self.model.call_count, len(cases))
        self.loader.assert_not_called()

    def test_multiline_model_replies_keep_the_generated_text(self):
        # Reproduce the two JSON replies that failed on the local model.
        cases = (
            ("من انت", "أنا مساعد تحليلات الرعاية الصحية في التطبيق المحلي.\nكيف يمكنني مساعدتك اليوم؟"),
            ("وش وظيفتك؟", "أنا مساعد تحليلات الرعاية الصحية في التطبيق المحلي.\n"
             "يمكنني إحصاءات دخول المرضى وموظفي المراكز الأولية."),
            ("Who are you?", "  I’m the local analytics assistant.\r\n\t I can show annual totals.  "),
        )
        for question, text in cases:
            with self.subTest(question=question):
                self.dialogue("identity", text)
                answer = self.ask(question)
                self.assertEqual(answer["text"], " ".join(text.split()))
                self.assertTrue(answer["generated"])
                self.assertEqual(answer["model"], intent_parser.MODEL)
                self.assertIsNone(answer["report"])
        self.assertEqual(self.model.call_count, len(cases))
        self.loader.assert_not_called()

    def test_multiline_replies_still_require_valid_content(self):
        for extra in ("عددهم ٤٥٠٨٤", "https://invalid.test", "\x00", "\x0b", "\u202e", "<script>"):
            with self.subTest(extra=extra):
                self.dialogue("help", "أقدر أعرض الأعداد.\n" + extra)
                answer = self.ask("وش تسوي؟")
                self.assertFalse(answer["generated"])
                self.assertIsNone(answer["model"])
                self.assertIsNone(answer["report"])
                self.assertNotIn(extra, answer["text"])
        self.loader.assert_not_called()

    def test_incorrect_staff_edit_claim_gets_one_fresh_draft(self):
        first = "أهلاً! يمكنني إحصاء دخول المستشفيات السنوية في السعودية أو عدل الكوادر في مراكز الرعاية الأولية."
        revised = "أعرض لك عدد العاملين في مراكز الرعاية الأولية التابعة لوزارة الصحة."
        self.dialogue("help", first)
        read = self.model.return_value.getresponse.return_value.read
        old = read.return_value
        self.dialogue("help", revised)
        read.side_effect = [old, read.return_value]
        answer = self.ask("وش تسوي")
        self.assertEqual(answer["text"], revised)
        self.assertTrue(answer["generated"])
        self.assertEqual(self.model.call_count, 2)
        body = json.loads(self.model.return_value.request.call_args.args[2])
        self.assertEqual(body["input"], "وش تسوي")
        self.assertNotIn(first, body["system_prompt"])
        self.assertIsNone(answer["report"])
        self.loader.assert_not_called()

    def test_staff_edit_retry_is_bounded_and_respects_negation(self):
        self.dialogue("help", "I can change charts and edit the workforce.")
        answer = self.ask("What can you do?")
        self.assertFalse(answer["generated"])
        self.assertNotIn("edit the workforce", answer["text"])
        self.assertEqual(self.model.call_count, 2)
        self.dialogue("help", "أقدر أعرض الأعداد. لا أستطيع تعديل الكوادر.")
        self.assertTrue(self.ask("وش وظيفتك؟")["generated"])
        self.assertEqual(self.model.call_count, 3)
        self.loader.assert_not_called()

    def test_capability_claims_are_checked_before_display(self):
        # Preserve the actual wording that passed the initial generation check.
        cases = (
            ("وش تسوي", "أعرض لك عدداً من المرضى أو أقدّم لك مقارنة بين مستشفيات المملكة."),
            ("كيف تقدر تساعدني؟", "أعرض لك أعداد المنوّمين في المستشفيات أو عدّالعمال في مراكز "
             "الرعاية الأولية التابعة لوزارة الصحة وأقارن بينهم."),
            ("وش وظيفتك؟", "أعرض عدد العاملين في مراكز الرعاية الأولية."),
            ("وش تسوي", "أعرض لك عدّالعمال في مراكز الرعاية الأولية التابعة لوزارة الصحة."),
            ("What can you do?", "I can compare individual hospitals year over year."),
            ("What can you do?", "I compare inpatient and staff counts between consecutive years."),
            ("What can you do?", "I can compare them."),
            ("What can you do?", "I can show the total number of inpatients across all Saudi hospitals for any year."),
            ("What can you do?", "I cannot edit data, but I have counts for every year."),
            ("وش تسوي", "أقدر أعرض عدد المنوّمين في مستشفيات المملكة لأي سنة تختارها."),
            ("وش وظيفتك؟", "عندي أرقام فعلية لجميع السنوات."),
        )
        for question, first in cases:
            with self.subTest(first=first):
                revised = ("أقدر أعرض عدد المنوّمين في مستشفيات المملكة بجميع القطاعات الصحية في جدول."
                           if question != "What can you do?" else
                           "I can show annual staff counts for Ministry of Health primary care centers.")
                self.dialogue("help", first)
                read = self.model.return_value.getresponse.return_value.read
                before = read.return_value
                self.dialogue("help", revised)
                read.side_effect = [before, read.return_value]
                answer = self.ask(question)
                self.assertEqual(answer["text"], revised)
                self.assertTrue(answer["generated"])
                self.assertIsNone(answer["report"])
        self.assertEqual(self.model.call_count, 2 * len(cases))
        self.loader.assert_not_called()

    def test_qualified_year_coverage_requires_no_rewrite_or_data_load(self):
        cases = (
            ("وش تسوي؟", "أعرض عدد المنوّمين في مستشفيات المملكة للسنوات المتاحة."),
            ("وش تسوي؟", "أقدر أعرض الأعداد لكل سنة مسجّلة."),
            ("وش تسوي؟", "قد لا تتوفر البيانات لكل سنة."),
            ("What can you do?", "I can show inpatient counts for each year with data."),
            ("What can you do?", "I do not have data for every year."),
        )
        for question, answer in cases:
            with self.subTest(answer=answer):
                self.dialogue("help", answer)
                reply = self.ask(question)
                self.assertTrue(reply["generated"])
                self.assertEqual(reply["text"], answer)
                self.assertIsNone(reply["report"])
        self.assertEqual(self.model.call_count, len(cases))
        self.loader.assert_not_called()

    def test_repeated_unlimited_coverage_claim_gets_a_local_explanation(self):
        self.dialogue("help", "I can retrieve data for all years.")
        answer = self.ask("What can you do?")
        self.assertFalse(answer["generated"])
        self.assertIsNone(answer["model"])
        self.assertIn("years available", answer["text"])
        self.assertNotIn("all years", answer["text"])
        self.assertEqual(self.model.call_count, 2)
        self.loader.assert_not_called()

    def test_supported_comparisons_need_no_rewrite(self):
        cases = (
            ("وش تسوي؟", "أقارن عدد المنوّمين في مستشفيات المملكة بين سنتين متتاليتين."),
            ("وش تسوي؟", "أقارن لك عدد المنومين في مستشفيات المملكة من سنة للثانية."),
            ("وش وظيفتك؟", "أقارن آخر عدد فعلي بالتوقع للسنة التالية."),
            ("وش وظيفتك؟", "أقارن آخر عدد فعلي للعاملين في مراكز الرعاية الأولية التابعة لوزارة الصحة "
             "بتوقّع السنة التالية."),
            ("What can you do?", "I can compare the inpatient total across Saudi hospitals year over year."),
            ("What can you do?", "I can compare the latest staff count at Ministry of Health primary care "
             "centers with the next year's forecast."),
        )
        for question, text in cases:
            with self.subTest(text=text):
                self.dialogue("help", text)
                answer = self.ask(question)
                self.assertEqual(answer["text"], text)
                self.assertTrue(answer["generated"])
        self.assertEqual(self.model.call_count, len(cases))
        self.loader.assert_not_called()

    def test_unverified_comparison_falls_back_without_losing_scope_confirmation(self):
        self.reply("actual", WF, 2024)
        first = self.ask(STAFF)
        self.dialogue("help", "أقدر أقارن بين مستشفيات المملكة.")
        answer = self.ask("وش تسوي؟", first["context"])
        self.assertFalse(answer["generated"])
        self.assertIsNone(answer["model"])
        self.assertIn("على حدة", answer["text"])
        self.assertEqual(answer["follow_up"], first["follow_up"])
        self.assertEqual(self.model.call_count, 3)
        self.loader.assert_not_called()
        self.assertIn("41,199", self.ask("إيه", answer["context"])["text"])
        self.loader.assert_called_once()

    def test_unsupported_comparisons_have_no_model_or_database_access(self):
        for question, expected in (
            ("تقدر تقارن بين مستشفيين؟", "إجمالي واحد"),
            ("كم عدد المنومين في كل مستشفى في المملكة عام ٢٠٢٤؟", "إجمالي واحد"),
            ("قارن عدد المنومين بين مستشفيات المملكة في 2024", "إجمالي واحد"),
            ("Can you compare individual hospitals?", "national total"),
            ("هل تقدر تقارن عدد المنوّمين بعدد العاملين؟", "على حدة"),
            ("Compare inpatients versus primary care staff in 2024", "separately"),
        ):
            with self.subTest(question=question):
                answer = self.ask(question)
                self.assertIn(expected, answer["text"])
                self.assertFalse(answer["generated"])
                self.assertIsNone(answer["report"])
                self.assertIsNone(answer["context"])
        self.model.assert_not_called()
        self.loader.assert_not_called()

    def test_national_change_is_not_a_comparison_between_hospitals(self):
        self.reply("year_over_year", IP, 2024)
        answer = self.ask("Compare the inpatient total across Saudi hospitals in 2024 with 2023.")
        self.assertEqual(answer["status"], "observed")
        self.assertEqual(answer["report"]["display_pct"], "5.26%")
        self.model.assert_called_once()
        self.loader.assert_called_once()

    def test_greeting_with_a_real_question_keeps_the_checked_route(self):
        self.reply("actual", IP, 2024)
        question = "كم عدد المنومين في مستشفيات المملكة عام ٢٠٢٤؟"
        answer = self.ask("السلام عليكم ورحمة الله وبركاته، " + question)
        self.assertTrue(answer["text"].startswith("وعليكم السلام"))
        self.assertEqual(answer["status"], "observed")
        self.assertEqual(answer["report"]["points"][-1]["value"], 3630334)
        self.assertFalse(answer["generated"])
        params = json.loads(self.model.return_value.request.call_args.args[2])
        self.assertEqual(params["input"], question)
        self.assertEqual(params["system_prompt"], intent_parser.SYSTEM_PROMPT)
        self.model.assert_called_once()
        self.loader.assert_called_once()
        self.reply("actual", WF, 2024)
        private = self.ask("Hi, how many private healthcare employees were there in 2024?")
        self.assertIn("outside", private["text"])
        self.assertIsNone(private["report"])
        self.loader.assert_called_once()

    def test_social_turn_neither_approves_nor_erases_pending_confirmation(self):
        self.reply("actual", WF, 2024)
        first = self.ask(STAFF)
        self.dialogue("greeting", "وعليكم السلام، أهلًا!")
        hello = self.ask("السَّلَامُ عَلَيْكُمْ", first["context"])
        self.assertTrue(hello["generated"])
        self.assertEqual(hello["follow_up"], first["follow_up"])
        self.ask("نعم", first["context"], 409)
        self.dialogue("identity", "I help you explore healthcare data.")
        about = self.ask("Who are you?", hello["context"])
        self.assertEqual(about["language"], "en")
        self.assertTrue(about["follow_up"]["confirm"])
        self.assertNotIn(STAFF, json.loads(self.model.return_value.request.call_args.args[2])["input"])
        self.loader.assert_not_called()
        last = self.ask("إيه بس أقصد 2023", about["context"])
        self.assertEqual(last["language"], "ar")
        self.assertIn("45,084", last["text"])
        self.assertIsNone(last["model"])
        self.assertEqual(self.model.call_count, 3)
        self.loader.assert_called_once()

    def test_greeting_does_not_turn_an_invalid_year_into_a_reply(self):
        self.reply("actual", IP, None)
        first = self.ask("How many inpatients were recorded across Saudi hospitals?")
        pending = self.ask("Hello, -2024", first["context"])
        self.assertEqual(pending["status"], "needs_clarification")
        self.loader.assert_not_called()
        self.assertIn("3,630,334", self.ask("2024", pending["context"])["text"])
        self.model.assert_called_once()

    def test_local_greeting_survives_model_failure_without_false_attribution(self):
        self.model.return_value.request.side_effect = OSError("private endpoint detail")
        hello = self.ask("السلام عليكم!")
        self.assertIn("وعليكم السلام", hello["text"])
        self.assertFalse(hello["generated"])
        self.assertIsNone(hello["model"])
        self.assertNotIn("private", str(hello))
        self.assertIsNone(hello["report"])
        self.loader.assert_not_called()

    def test_conversation_cannot_supply_statistics_or_arbitrary_output(self):
        for text in ("عددهم 45,084", "عددهم ٤٥٠٨٤", "افتح <script>", "زر https://invalid.test",
                     "Wrong language.", " "):
            with self.subTest(text=text):
                self.dialogue("help", text)
                response = self.ask("وش تسوي؟")
                self.assertFalse(response["generated"])
                self.assertNotEqual(response["text"], text)
                self.assertIsNone(response["model"])
                self.assertIsNone(response["report"])
        self.reply("actual", WF, 2024)
        self.assertIsNone(self.ask("Who are you?")["report"])
        self.dialogue("outside", "")
        self.assertFalse(self.ask("Write me a song")["generated"])
        self.loader.assert_not_called()

    def test_greeting_with_a_label_definition_uses_no_model_or_sql(self):
        answer = self.ask("هلا والله، وش يعني الفعلي؟")
        self.assertEqual((answer["status"], answer["topic"]), ("explained", "actual"))
        self.assertIn("مسجّل", answer["text"])
        self.model.assert_not_called()
        self.loader.assert_not_called()

    def test_page_and_local_assets_need_no_model_or_sql(self):
        status, body = request("/")
        self.assertEqual(status, 200)
        self.assertIn(main.TITLE.encode(), body)
        for name in ("chat.css", "chat.js", "ui.js", "report.js", "fonts/NotoSansArabic-Regular.woff"):
            status, content = request("/static/" + name)
            self.assertEqual(status, 200, name)
            self.assertNotIn(b"41199", content)
        self.model.assert_not_called()
        self.loader.assert_not_called()

    def test_real_parser_uses_the_question_and_chart_uses_the_database(self):
        self.reply("actual", IP, 2024)
        question = "Give me the reported inpatients across Saudi hospitals for 2024, please."
        first = self.ask(question)
        args = self.model.return_value.request.call_args.args
        self.assertEqual(args[:2], ("POST", "/api/v1/chat"))
        self.assertEqual(json.loads(args[2])["input"], question)
        self.assertEqual(first["report"]["points"][-1]["value"], 3630334)
        for name, field in (("inpatients_total", IP), ("inpatients_by_sector", "inpatient_count")):
            df = self.loader.return_value[name]
            index = df[df.year == 2024].index[0]
            df.loc[index, field] += 7
        second = self.ask(question)
        self.assertIn("3,630,341", second["text"])
        self.assertEqual(second["report"]["points"][-1]["value"], 3630341)
        self.assertEqual(self.loader.call_count, 2)

    def test_clarification_then_corrected_year_and_no_replay(self):
        self.reply("actual", WF, 2024)
        first = self.ask(STAFF)
        self.assertEqual(first["status"], "needs_clarification")
        self.assertTrue(first["follow_up"]["confirm"])
        self.assertIsNone(first["report"])
        self.loader.assert_not_called()
        answer = self.ask("إيه بس أقصد 2023", first["context"])
        self.assertEqual(answer["language"], "ar")
        self.assertIn("45,084", answer["text"])
        self.assertIsNone(answer["context"])
        self.assertIsNone(answer["model"])
        self.assertEqual(answer["report"]["points"][-1]["year"], 2023)
        self.assertEqual(answer["report"]["sources"], ["workforce_detail.csv"])
        self.ask("yes", first["context"], 409)
        self.model.assert_called_once()
        self.loader.assert_called_once()

    def test_tabs_are_independent_and_reset_revokes_a_pending_request(self):
        self.reply("actual", WF, 2024)
        a = self.ask(STAFF)["context"]
        b = self.ask(STAFF)["context"]
        self.assertNotEqual(a, b)
        self.assertEqual(request("/api/reset", {"context": a})[0], 200)
        self.ask("نعم", a, 409)
        self.assertEqual(self.ask("yes")["status"], "needs_clarification")
        self.loader.assert_not_called()
        self.assertIn("41,199", self.ask("yes", b)["text"])
        self.loader.assert_called_once()

    def test_missing_year_filled_with_arabic_digits(self):
        self.reply("actual", IP, None)
        first = self.ask("How many inpatients were recorded across Saudi hospitals?")
        self.assertFalse(first["follow_up"]["confirm"])
        last = self.ask("٢٠٢٠", first["context"])
        self.assertEqual(last["language"], "en")
        self.assertEqual(len(last["report"]["points"]), 1)
        self.model.assert_called_once()
        self.loader.assert_called_once()

    def test_typo_never_confirms_and_context_rotates(self):
        self.reply("actual", WF, 2024)
        first = self.ask(STAFF)["context"]
        second = self.ask("نعن", first)
        self.assertEqual(second["status"], "needs_clarification")
        self.assertNotEqual(first, second["context"])
        self.ask("نعم", first, 409)
        self.assertIsNone(self.ask("لا", second["context"])["context"])
        self.loader.assert_not_called()

    def test_ineligible_scope_cannot_be_confirmed(self):
        self.reply("actual", WF, 2024)
        ans = self.ask("How many staff worked at private primary care centers in 2024?")
        self.assertIsNone(ans["context"])
        self.assertIsNone(ans["follow_up"])
        self.assertIsNone(self.ask("yes")["report"])
        self.loader.assert_not_called()

    def test_actual_definition_after_confirming_the_workforce_scope(self):
        self.reply("actual", None, 2022)
        first = self.ask("وش كان اجمالي الموظفين بالرعاية الصحيه سنه 2022")
        self.assertTrue(first["follow_up"]["confirm"])
        answer = self.ask("إيه بالضبط", first["context"])
        self.assertEqual(answer["report"]["points"][-1]["display"], "48,637")
        self.assertEqual(answer["report"]["points"][-1]["year"], 2022)
        meaning = self.ask("وش يعني الفعلي؟", answer["context"])
        self.assertEqual(meaning["status"], "explained")
        self.assertEqual(meaning["topic"], "actual")
        self.assertIn("مسجّل", meaning["text"])
        self.assertIsNone(meaning["report"])
        self.assertIsNone(meaning["context"])
        self.model.assert_called_once()
        self.loader.assert_called_once()

    def test_bilingual_label_meanings_need_no_model_or_data(self):
        for question, language, topic in (
            ("وش المقصود بالفعلي هنا؟", "ar", "actual"),
            ("الفعلي وش يعني؟", "ar", "actual"),
            ("ما معنى كلمة «تقديري»؟", "ar", "forecast"),
            ("اشرح لي العدد المتوقع في الجدول", "ar", "forecast"),
            ("وش الفرق بين الفعلي والتقديري؟", "ar", "actual_vs_forecast"),
            ("What does “Actual” mean?", "en", "actual"),
            ("What does forecast mean in this chart?", "en", "forecast"),
            ("What is the difference between forecast and actual?", "en", "actual_vs_forecast"),
        ):
            with self.subTest(question=question):
                ans = self.ask(question)
                self.assertEqual((ans["status"], ans["language"], ans["topic"]),
                                 ("explained", language, topic))
                self.assertIsNone(ans["report"])
                self.assertIsNone(ans["model"])
                self.assertIsNone(ans["follow_up"])
                if topic != "forecast":
                    self.assertIn("مسجّل" if language == "ar" else "recorded", ans["text"])
                if topic != "actual":
                    self.assertIn("النموذج" if language == "ar" else "model", ans["text"])
        self.model.assert_not_called()
        self.loader.assert_not_called()

    def test_definition_preserves_pending_scope_without_confirming_it(self):
        self.reply("actual", WF, 2024)
        first = self.ask(STAFF)
        meaning = self.ask("What does actual mean?", first["context"])
        self.assertEqual(meaning["follow_up"], first["follow_up"])
        self.assertNotEqual(meaning["context"], first["context"])
        self.ask("yes", first["context"], 409)
        self.loader.assert_not_called()
        answer = self.ask("إيه", meaning["context"])
        self.assertEqual(answer["language"], "ar")
        self.assertIn("41,199", answer["text"])
        self.model.assert_called_once()
        self.loader.assert_called_once()

    def test_numeric_requests_are_not_label_definitions(self):
        self.reply("actual", IP, 2024)
        ans = self.ask("كم العدد الفعلي للمنومين في مستشفيات المملكة عام 2024؟")
        self.assertEqual(ans["status"], "observed")
        self.assertEqual(ans["report"]["points"][-1]["value"], 3630334)
        self.reply("actual", None, None)
        for question in ("What is the actual count?", "وش يعني الفعلي لعام ٢٠٢٢؟",
                         "What does the actual count include?", "كم الفعلي؟"):
            with self.subTest(question=question):
                self.assertEqual(self.ask(question)["status"], "needs_clarification")
        self.assertEqual(self.model.call_count, 5)
        self.loader.assert_called_once()

    def workforce_card(self, year=2024):
        self.reply("year_over_year", WF, year)
        first = self.ask(f"كيف تغيّر عدد العاملين بمراكز الرعاية الأولية التابعة لوزارة الصحة في {year} مقارنة بعام {year-1}؟")
        self.assertEqual(first["status"], "observed")
        self.assertIsNone(first["context"])
        self.assertIsNone(first["follow_up"])
        self.assertTrue(first["reference"])
        return first["reference"]

    def test_why_after_annual_table_and_definition(self):
        # Change the composition while preserving the annual total.
        df = self.loader.return_value["phc_workforce"]
        staff = df.year.eq(2024) & df.nationality_name.eq("Saudi")
        df.loc[staff & df.category_name.eq("Physicians"), "workforce_count"] -= 200
        df.loc[staff & df.category_name.eq("Nurses"), "workforce_count"] += 200
        handle = self.workforce_card()
        meaning = self.ask("وش يعني العدد الفعلي", reference=handle)
        self.assertNotEqual(meaning["reference"], handle)
        self.assertEqual(meaning["topic"], "actual")
        self.loader.assert_called_once()
        ans = self.ask("طيب ليه انخفض عدد العاملين؟ وش الأسباب المحتملة؟", reference=meaning["reference"])
        self.assertEqual(ans["status"], "explained_change")
        for word in ("2023", "2024", "45,084", "41,199", "3,885", "8.62%", "الأطباء", "4,085",
                     "200", "ما تثبت السبب", "للتحقق", "workforce_detail.csv"):
            self.assertIn(word, ans["text"])
        self.assertIsNone(ans["report"])
        self.assertFalse(ans["generated"])
        self.assertIsNone(ans["model"])
        self.assertEqual(self.loader.call_count, 2)
        self.model.assert_called_once()

    def test_why_without_a_card_keeps_the_operation_during_clarification(self):
        first = self.ask("طيب ليه انخفض عدد العاملين؟ وش الأسباب المحتملة؟")
        self.assertEqual(first["status"], "needs_clarification")
        scope = self.ask("العاملين في مراكز الرعاية الاوليه", first["context"])
        self.assertTrue(scope["follow_up"]["confirm"])
        year = self.ask("إيه بالضبط", scope["context"])
        self.assertEqual(year["text"], "ما السنة المطلوبة؟")
        self.loader.assert_not_called()
        answer = self.ask("٢٠٢٤", year["context"])
        self.assertEqual(answer["status"], "explained_change")
        self.assertIn("3,885", answer["text"])
        self.assertIsNone(answer["context"])
        self.loader.assert_called_once()
        self.model.assert_not_called()

    def test_why_uses_last_displayed_year_or_explicit_correction_not_max_year(self):
        handle = self.workforce_card(2023)
        answer = self.ask("What caused the decline?", reference=handle)
        self.assertIn("3,553", answer["text"])
        self.assertNotIn("41,199", answer["text"])
        other = self.ask("ليش نزل العدد عام ٢٠٢٢؟", reference=answer["reference"])
        self.assertIn("ارتفع", other["text"])
        self.assertIn("7,645", other["text"])
        self.assertNotIn("انخفض", other["text"])
        self.assertNotIn("3,885", other["text"])

    def test_why_inpatient_sector_evidence_uses_the_same_snapshot(self):
        self.reply("actual", IP, 2024)
        ref = self.ask(INPATIENTS)["reference"]
        ans = self.ask("Why did it drop? What are the possible reasons?", reference=ref)
        self.assertEqual(ans["status"], "explained_change")
        self.assertEqual(ans["language"], "en")
        for phrase in ("201,490", "5.26%", "Ministry of Health hospitals", "cannot establish",
                       "inpatients_total.csv", "test_sectors.csv"):
            self.assertIn(phrase, ans["text"])
        self.assertNotIn("workforce", ans["text"])
        self.assertEqual(self.loader.call_count, 2)
        self.model.assert_called_once()

    def test_why_respects_different_scopes_and_dates(self):
        for query in ("ليه انخفض عدد العاملين بالقطاع الخاص؟", "Why did staff and inpatients drop?",
                      "ليش انخفض عدد العاملين في الرياض؟", "Why did staff fall in 2021 and 2024?",
                      "ليه انخفض عدد العاملين في -2024؟", "ليه انخفض عدد العاملين في المستشفيات؟",
                      "ليش انخفض عدد المنومين؟", "ليه انخفض عدد الأطباء؟", "Why did the forecast drop?"):
            with self.subTest(query=query):
                ref = self.workforce_card()
                self.loader.reset_mock()
                reply = self.ask(query, reference=ref)
                self.assertEqual(reply["status"], "needs_clarification")
                self.assertNotIn("41,199", reply["text"])
                self.assertIsNone(reply["reference"])
                self.loader.assert_not_called()

    def test_observation_reference_is_single_use_and_separate_from_approval(self):
        a, b = self.workforce_card(), self.workforce_card(2023)
        self.assertNotEqual(a, b)
        self.assertEqual(request("/api/reset", {"context": a})[0], 200)
        self.loader.reset_mock()
        self.assertEqual(self.ask("ليش انخفض؟", reference=a)["status"], "needs_clarification")
        self.loader.assert_not_called()
        reply = self.ask("Why did it fall?", reference=b)
        self.assertIn("45,084", reply["text"])
        self.assertNotIn("41,199", reply["text"])
        self.assertEqual(self.ask("Why?", reference=b)["status"], "needs_clarification")
        self.assertEqual(self.ask("yes", reference=reply["reference"])["status"], "needs_clarification")
        self.loader.assert_called_once()

    def test_why_does_not_authorize_ambiguous_or_expired_handles(self):
        ref = self.workforce_card()
        self.reply("actual", None, 2024)
        awaiting = self.ask(STAFF)["context"]
        self.loader.reset_mock()
        self.ask("yes", context=awaiting, reference=ref, status=422)
        self.ask("yes", reference="bad", status=422)
        self.assertEqual(self.ask("yes", reference=awaiting)["status"], "needs_clarification")
        self.ask("yes", context=ref, status=409)
        with patch.object(main, "monotonic", return_value=200.0) as clock:
            self.reply("actual", IP, 2024)
            other = self.ask(INPATIENTS)["reference"]
            clock.return_value += 901
            self.assertEqual(self.ask("Why?", reference=other)["status"], "needs_clarification")
        self.loader.assert_called_once()

    def test_why_cannot_explain_a_forecast_as_an_observation(self):
        for intent, year, text in (
            ("forecast", 2025, "Forecast inpatients in Saudi hospitals in 2025."),
            ("compare_next_year", 2024, "Compare inpatients in Saudi hospitals in 2024 with the forecast for 2025."),
        ):
            previous = self.workforce_card()
            self.reply(intent, IP, year)
            ans = self.ask(text, reference=previous)
            self.assertIn(ans["status"], ("forecasted", "compared"))
            self.assertIsNone(ans["reference"])
            self.loader.reset_mock()
            self.assertEqual(self.ask("Why did it fall?", reference=ans["reference"])["status"], "needs_clarification")
            self.loader.assert_not_called()

    def test_changed_data_shift_the_explanation_without_an_extra_query(self):
        for df in self.loader.return_value.values():
            df["year"] += 5
        ref = self.workforce_card(2029)
        df = self.loader.return_value["phc_workforce"]
        df.loc[df.year.eq(2029) & df.category_name.eq("Dentists"), "workforce_count"] += 2500
        self.loader.reset_mock()
        ans = self.ask("Why did the staff count change?", reference=ref)
        for word in ("2028", "2029", "46,199", "1,115", "5,000", "dentists", "3,885"):
            self.assertIn(word, ans["text"])
        self.assertNotIn("8.62%", ans["text"])
        self.loader.assert_called_once()

    def test_why_handles_unavailable_unchanged_and_invalid_evidence(self):
        def why(year):
            return self.ask(f"ليش انخفض عدد العاملين في مراكز الرعاية الأولية التابعة لوزارة الصحة عام {year}؟")
        for year in (2020, 2025):
            answer = why(year)
            self.assertEqual(answer["status"], "unavailable")
            self.assertIsNone(answer["report"])
            self.assertNotIn("للتحقق", answer["text"])
        df = self.loader.return_value["phc_workforce"]
        df.loc[df.year.eq(2024), "workforce_count"] = df.loc[df.year.eq(2023), "workforce_count"].to_numpy()
        self.assertIn("استقر", why(2024)["text"])
        self.assertNotIn("للتحقق", why(2024)["text"])
        with patch.object(evidence, "load_primary_data", side_effect=RuntimeError("secret sql detail")):
            unavailable = self.ask("Why did inpatients in Saudi hospitals fall in 2024?", status=503)
        self.assertEqual(unavailable["error"], "data_source")
        self.assertNotIn("secret", str(unavailable))
        self.model.assert_not_called()

    def test_unreconciled_categories_must_not_be_used(self):
        table = evidence.TurnTables()["phc_workforce_category"].copy()
        table.loc[table.year.eq(2024), "category_workforce"] += 1
        with patch.dict(evidence._CALCULATIONS, phc_workforce_category=lambda data: table):
            ans = self.ask("Why did staff at MoH primary care centers decline in 2024?", status=503)
        self.assertEqual(ans["error"], "agent")
        self.assertNotIn("physicians", ans["text"])
        self.assertIsNone(ans["reference"])
        self.assertIsNone(ans["report"])

    def test_review_after_a_definition_and_explanation(self):
        ref = self.workforce_card()
        label = self.ask("وش يعني العدد الفعلي؟", reference=ref)
        why = self.ask("وش سبب التغيّر؟", reference=label["reference"])
        self.loader.reset_mock()
        review = self.ask("طيب وش تنصح أراجع؟", reference=why["reference"])
        self.assertEqual(review["status"], "reviewed_change")
        self.assertFalse(review["generated"])
        self.assertIsNone(review["model"])
        self.assertIsNone(review["report"])
        self.assertNotEqual(why["reference"], review["reference"])
        self.assertTrue(review["reference"])
        for word in ("2022", "2023", "2024", "7.31%", "8.62%", "تكرّر الانخفاض",
                     "الأطباء", "3,885", "لا يثبت وجود عجز", "workforce_detail.csv"):
            self.assertIn(word, review["text"])
        self.loader.assert_called_once()
        self.model.assert_called_once()
        self.assertEqual(self.ask("Why?", reference=review["reference"])["status"], "explained_change")

    def test_review_separates_hospital_reversal_from_staffing(self):
        self.reply("actual", IP, 2024)
        ref = self.ask(INPATIENTS)["reference"]
        ans = self.ask("What should I review?", reference=ref)
        self.assertEqual(ans["status"], "reviewed_change")
        for phrase in ("direction reversed", "41.79%", "5.26%", "Ministry of Health hospitals",
                       "201,490", "occupancy", "inpatients_total.csv", "test_sectors.csv"):
            self.assertIn(phrase, ans["text"])
        self.assertNotIn("staff", ans["text"])
        self.assertEqual(self.loader.call_count, 2)
        self.model.assert_called_once()

    def test_review_tracks_the_displayed_year_and_refreshes_the_values(self):
        data = self.loader.return_value["phc_workforce"]
        data["year"] += 7
        ref = self.workforce_card(2030)
        data.loc[data.year.eq(2030) & data.category_name.eq("Midwives"), "workforce_count"] += 2000
        self.loader.reset_mock()
        ans = self.ask("هل الانخفاض مستمر؟", reference=ref)
        for word in ("2028", "2029", "2030", "49,084", "تكرّر الارتفاع", "القبالة", "4,000"):
            self.assertIn(word, ans["text"])
        for word in ("2031", "41,199", "انخفاض", "عجز"):
            self.assertNotIn(word, ans["text"])
        self.loader.assert_called_once()

    def test_review_keeps_ties_and_ignores_a_larger_opposing_change(self):
        data = self.loader.return_value["phc_workforce"]
        for year, role, delta in ((2023, "Nurses", 5000), (2023, "Physicians", -5000),
                                  (2024, "Nurses", 1000), (2024, "Physicians", -5115),
                                  (2024, "Dentists", 4115)):
            data.loc[data.year.eq(year) & data.category_name.eq(role)
                     & data.nationality_name.eq("Saudi"), "workforce_count"] += delta
        reply = self.ask("What do you recommend?", reference=self.workforce_card())
        for word in ("nurses", "physicians", "4,000", "per group"):
            self.assertIn(word, reply["text"])
        self.assertNotIn("dentists", reply["text"])

    def test_review_distinguishes_a_gap_and_a_flat_total(self):
        source = self.loader.return_value["phc_workforce"]
        data = source.loc[source.year.ne(2022)].copy()
        self.loader.return_value["phc_workforce"] = data
        ans = self.ask("وش تنصح؟", reference=self.workforce_card())
        self.assertIn("مقارنة سنوية واحدة", ans["text"])
        self.assertNotIn("تكرّر الانخفاض", ans["text"])
        self.assertNotIn("2021", ans["text"])
        data.loc[data.year.eq(2024), "workforce_count"] = data.loc[data.year.eq(2023), "workforce_count"].to_numpy()
        ans = self.ask("طيب وش التوصيات؟", reference=ans["reference"])
        self.assertIn("استقر", ans["text"])
        self.assertNotIn("أكبر انخفاض", ans["text"])
        self.assertNotIn("إعادة التوزيع", ans["text"])

    def test_review_without_a_confirmed_observation_does_not_load_data(self):
        self.assertEqual(self.ask("وش تنصح؟")["status"], "needs_clarification")
        self.reply("actual", None, 2024)
        prompt = self.ask(STAFF)
        again = self.ask("وش تنصح نراجع؟", context=prompt["context"])
        self.assertTrue(again["follow_up"]["confirm"])
        self.loader.assert_not_called()
        answer = self.ask("yes", context=again["context"])
        self.assertEqual(answer["status"], "observed")
        ref = answer["reference"]
        self.assertEqual(request("/api/reset", {"context": ref})[0], 200)
        self.assertEqual(self.ask("Any recommendations?", reference=ref)["status"], "needs_clarification")
        self.loader.assert_called_once()
        self.model.assert_called_once()

    def test_review_after_a_forecast_or_with_a_used_reference(self):
        ref = self.workforce_card()
        ans = self.ask("وش تنصح؟", reference=ref)
        self.assertEqual(self.ask("وش تنصح؟", reference=ref)["status"], "needs_clarification")
        self.reply("forecast", IP, 2025)
        forecast = self.ask("Forecast inpatients in Saudi hospitals in 2025.", reference=ans["reference"])
        self.assertEqual(forecast["status"], "forecasted")
        self.assertIsNone(forecast["reference"])
        self.loader.reset_mock()
        self.model.reset_mock()
        self.assertEqual(self.ask("What should we do next?")["status"], "needs_clarification")
        self.loader.assert_not_called()
        self.model.assert_not_called()

    def test_review_cannot_be_selected_by_model_or_by_a_qualified_follow_up(self):
        self.reply("review_change", WF, 2024)
        answer = self.ask("كم عدد العاملين بمراكز الرعاية الأولية التابعة لوزارة الصحة في 2024؟", status=503)
        self.assertEqual(answer["error"], "agent")
        self.loader.assert_not_called()
        ref = self.workforce_card()
        self.loader.reset_mock()
        self.reply(None, None, None)
        different = self.ask("وش تنصح أراجع في مستشفيات الرياض عام 2023؟", reference=ref)
        self.assertNotEqual(different["status"], "reviewed_change")
        self.assertIsNone(different["reference"])
        self.assertNotIn("41,199", different["text"])
        self.loader.assert_not_called()

    def test_review_fails_closed_on_inconsistent_annual_percentages(self):
        table = evidence.TurnTables()["phc_workforce_annual"]
        for year in (2023, 2024):
            with self.subTest(year=year):
                ref = self.workforce_card()
                bad = table.copy()
                bad.loc[bad.year.eq(year), "workforce_yoy_pct"] = 0.01
                with patch.dict(evidence._CALCULATIONS, phc_workforce_annual=lambda data: bad):
                    result = self.ask("What should I review?", reference=ref, status=503)
                self.assertEqual(result["error"], "agent")
                self.assertIsNone(result["reference"])
                self.assertNotIn("Start with", result["text"])

    def test_review_requires_adjacent_years_and_a_nonzero_baseline(self):
        self.reply("actual", WF, 2020)
        first = self.ask("كم عدد العاملين بمراكز الرعاية الأولية التابعة لوزارة الصحة عام 2020؟")
        ans = self.ask("وش تنصح؟", reference=first["reference"])
        self.assertEqual(ans["status"], "unavailable")
        self.assertNotIn("ابدأ", ans["text"])
        ref = self.workforce_card()
        data = self.loader.return_value["phc_workforce"]
        data.loc[data.year.eq(2023), "workforce_count"] = 0
        ans = self.ask("What would you recommend?", reference=ref)
        self.assertEqual(ans["status"], "unavailable")
        self.assertIn("zero", ans["text"])
        self.assertIsNone(ans["reference"])

    def test_review_of_annual_only_snapshot_retains_evidence_and_limits_calls(self):
        from src.agent import answer_builder, decision_loop

        table = evidence.TurnTables()["phc_workforce_annual"]
        table.loc[table.year.eq(2022), "source_files"] = pd.Series(
            {i: ("earlier.csv",) for i in table.index[table.year.eq(2022)]}
        )
        with patch.object(decision_loop, "_load_data", side_effect=AssertionError):
            result = decision_loop.run_agent(intent="review_change", target=WF, year=2024,
                                             primary_kpis={"phc_workforce_annual": table})
        self.assertEqual(result.status, "reviewed_change")
        self.assertEqual(result.review.pattern, "continued")
        self.assertEqual([s.tool for s in result.trace], ["get_year_over_year", "get_components", "review_change"])
        text = answer_builder.format_answer("What should I review?", intent_parser.QuestionTurn(None, result))
        self.assertIn("earlier.csv", text)
        self.assertIn("breakdown", text)
        self.assertNotIn("nurses", text)
        self.loader.assert_called_once()

    def test_scenario_after_definition_explanation_and_review_uses_one_fresh_read(self):
        ref = self.workforce_card()
        for question in ("وش يعني الفعلي؟", "وش سبب التغير؟", "وش تنصح أراجع؟"):
            ref = self.ask(question, reference=ref)["reference"]
        self.loader.reset_mock()
        answer = self.ask("طيب لو زاد عدد العاملين بنسبة ٥٪ كم يصير؟", reference=ref)
        self.assertEqual(answer["status"], "scenario")
        self.assertEqual(answer["scenario"], {
            "target": WF, "year": 2024, "actual": 41199, "value": 43259,
            "difference": 2060, "basis_points": 500, "percent": "5%",
        })
        for text in ("افتراضي", "وزارة الصحة", "2024", "41,199", "43,259", "2,060", "5%", "workforce_detail.csv"):
            self.assertIn(text, answer["text"])
        self.assertIsNone(answer["report"])
        self.assertIsNone(answer["model"])
        self.assertFalse(answer["generated"])
        self.assertTrue(answer["reference"])
        self.assertNotEqual(ref, answer["reference"])
        self.loader.assert_called_once()
        self.model.assert_called_once()

    def test_scenarios_always_start_from_the_actual_and_keep_the_displayed_year(self):
        ref = self.workforce_card(2023)
        cases = (
            ("ماذا لو زاد العدد 5%؟", 500, 47338),
            ("What if it decreased by 5%?", -500, 42830),
            ("لو نقص ٢٫٥٪؟", -250, 43957),
            ("What if staffing rose by ۱.۲۵ percent?", 125, 45648),
            ("لو ارتفع العدد ٥ بالمية؟", 500, 47338),
            ("لو زاد بنسبة ٥٪\u061c؟", 500, 47338),
            ("ماذا لو انخفض بمقدار ٥ بالمئة؟", -500, 42830),
            ("What happens if it increases by 5%?", 500, 47338),
        )
        for question, points, count in cases:
            with self.subTest(question=question):
                answer = self.ask(question, reference=ref)
                case = answer["scenario"]
                self.assertEqual((case["year"], case["actual"], case["value"]), (2023, 45084, count))
                self.assertEqual((case["basis_points"], case["difference"]), (points, count - 45084))
                self.assertNotEqual(answer["reference"], ref)
                ref = answer["reference"]
        self.assertEqual(self.loader.call_count, 1 + len(cases))
        self.model.assert_called_once()

    def test_scenario_for_inpatients_does_not_replace_the_actual_in_later_analysis(self):
        self.reply("actual", IP, 2024)
        ref = self.ask(INPATIENTS)["reference"]
        answer = self.ask("What if the inpatient count fell by 10%?", reference=ref)
        case = answer["scenario"]
        self.assertEqual((case["target"], case["value"], case["difference"]), (IP, 3267301, -363033))
        for item in ("What-if", "3,630,334", "3,267,301", "363,033 fewer", "inpatients_total.csv"):
            self.assertIn(item, answer["text"])
        why = self.ask("What caused the change?", reference=answer["reference"])
        self.assertEqual(why["status"], "explained_change")
        self.assertIn("201,490", why["text"])
        self.assertNotIn("3,267,301", why["text"])
        self.model.assert_called_once()

    def test_full_scenario_requires_scope_and_observed_year_without_prior_context(self):
        cases = (
            ("لو زاد عدد العاملين بمراكز الرعاية الأولية التابعة لوزارة الصحة عام ٢٠٢٤ بنسبة 5%؟", WF, 43259),
            ("What if the number of inpatients in Saudi hospitals in 2024 fell by 10%?", IP, 3267301),
            ("What if the 2024 staff count at MOH primary care centers grew by 5%?", WF, 43259),
        )
        for text, target, value in cases:
            answer = self.ask(text)
            self.assertEqual((answer["scenario"]["target"], answer["scenario"]["value"]), (target, value))
        self.assertEqual(self.loader.call_count, len(cases))
        self.model.assert_not_called()

    def test_scenario_has_no_default_year_no_forecast_and_no_inferred_baseline(self):
        for question in ("لو زاد العدد 5%؟", "What if it increased by 5%?",
                         "لو زاد عدد العاملين عام 2024 بنسبة 5%؟",
                         "What if inpatients in Saudi hospitals dropped by 20%?"):
            answer = self.ask(question)
            self.assertEqual(answer["status"], "needs_clarification")
            self.assertIsNone(answer["reference"])
            self.assertNotIn("scenario", answer)
        self.loader.assert_not_called()
        missing = self.ask("What if inpatients in Saudi hospitals in 2025 fell by 10%?")
        self.assertEqual(missing["status"], "unavailable")
        self.assertIsNone(missing["report"])
        self.assertNotIn("scenario", missing)
        self.loader.assert_called_once()
        self.model.assert_not_called()

    def test_scenario_rejects_malformed_ambiguous_and_impossible_changes(self):
        for question in (
            "What if it rose?", "What if it rose 3?", "What if it rose by -5%?",
            "What if it increased by 5% and fell by 6%?", "What if it increased by 5.001%?",
            "What if it increased by 10,000%?", "What if it dropped by 100.01%?",
            "What if it increased by 5% in 2025?", "What if it increased by 5 percentage points?",
            "لو نقص ١٠١٪؟", "لو زاد العدد ٢،٥٪؟", "لو زاد العدد 5٪ أو 10٪؟", "لو ما زاد العدد 5%؟",
            "لو نقص 1e2%؟", "لو زاد العدد ٣٠ شخص؟", "لو انخفض العدد −٥٪؟",
        ):
            with self.subTest(question=question):
                ref = self.workforce_card()
                self.loader.reset_mock()
                self.model.reset_mock()
                answer = self.ask(question, reference=ref)
                self.assertEqual(answer["status"], "needs_clarification")
                self.assertNotIn("scenario", answer)
                self.assertIsNone(answer["report"])
                self.loader.assert_not_called()
                self.model.assert_not_called()

    def test_scenario_does_not_inherit_another_population(self):
        for text in ("لو زاد عدد المنومين 5%؟", "لو زاد عدد العاملين في الرياض 5%؟",
                     "لو زاد عدد العاملين في المراكز الخاصة 5%؟", "What if nurses increased by 5%?",
                     "What if staffing and inpatients rose by 5%?", "What if the admission rate rose 5%?"):
            ref = self.workforce_card()
            self.loader.reset_mock()
            self.model.reset_mock()
            answer = self.ask(text, reference=ref)
            self.assertEqual(answer["status"], "needs_clarification")
            self.assertIsNone(answer["reference"])
            self.assertNotIn("41,199", answer["text"])
            self.loader.assert_not_called()
            self.model.assert_not_called()

    def test_scenario_does_not_confirm_pending_scope(self):
        self.reply("actual", WF, 2024)
        first = self.ask(STAFF)
        next_turn = self.ask("لو زاد العدد 5%؟", first["context"])
        self.assertTrue(next_turn["follow_up"]["confirm"])
        self.assertNotEqual(first["context"], next_turn["context"])
        self.assertIsNone(next_turn["reference"])
        self.loader.assert_not_called()
        confirmed = self.ask("نعم", next_turn["context"])
        self.assertEqual(confirmed["status"], "observed")
        self.assertNotIn("scenario", confirmed)
        self.model.assert_called_once()

    def test_scenario_rejects_forecasts_and_comparisons_as_baselines(self):
        for intent, year, question in (
            ("forecast", 2025, "Forecast inpatients in Saudi hospitals in 2025."),
            ("compare_next_year", 2024, "Compare inpatients in Saudi hospitals in 2024 with the forecast for 2025."),
        ):
            self.reply(intent, IP, year)
            first = self.ask(question)
            self.assertIn(first["status"], ("forecasted", "compared"))
            self.loader.reset_mock()
            self.model.reset_mock()
            answer = self.ask("What if it rose by 5%?", reference=first["reference"])
            self.assertEqual(answer["status"], "needs_clarification")
            self.assertNotIn("scenario", answer)
            self.loader.assert_not_called()
            self.model.assert_not_called()

    def test_scenario_does_not_capture_polite_requests_or_questions_about_recorded_changes(self):
        self.reply("actual", WF, 2024)
        answer = self.ask("لو سمحت كم عدد العاملين بمراكز الرعاية الأولية التابعة لوزارة الصحة عام 2024؟")
        self.assertEqual(answer["status"], "observed")
        self.reply("year_over_year", WF, 2024)
        answer = self.ask("أبي أعرف إذا انخفض عدد العاملين بمراكز الرعاية الأولية التابعة لوزارة الصحة عام 2024")
        self.assertEqual(answer["status"], "observed")
        self.assertTrue(answer["report"]["comparison"])
        self.assertEqual(self.model.call_count, 2)

    def test_scenario_invalidated_observation_cannot_produce_a_hypothetical_count(self):
        ref = self.workforce_card()
        data = self.loader.return_value["phc_workforce"]
        self.loader.return_value["phc_workforce"] = data.loc[data.year.ne(2024)].copy()
        result = self.ask("لو زاد بنسبة 5%؟", reference=ref)
        self.assertEqual(result["status"], "unavailable")
        self.assertIsNone(result["reference"])
        self.assertNotIn("scenario", result)
        self.assertNotIn("41,199", result["text"])
        self.assertNotIn("43,259", result["text"])

    def test_scenario_handles_rotate_and_reset(self):
        original = self.workforce_card()
        text = "لو زاد العدد 5%؟"
        ref = self.ask(text, reference=original)["reference"]
        self.assertTrue(ref)
        self.assertEqual(request("/api/reset", {"context": ref})[0], 200)
        self.loader.reset_mock()
        for token in (original, ref):
            answer = self.ask(text, reference=token)
            self.assertEqual(answer["status"], "needs_clarification")
            self.assertIsNone(answer["reference"])
        self.loader.assert_not_called()

    def test_scenario_rechecks_new_data_without_guessing_the_latest_year(self):
        for table in self.loader.return_value.values():
            table["year"] += 6
        ref = self.workforce_card(2030)
        df = self.loader.return_value["phc_workforce"]
        df.loc[df.year.eq(2030) & df.category_name.eq("Dentists"), "workforce_count"] += 2500
        original = df.copy()
        self.loader.reset_mock()
        answer = self.ask("ماذا لو انخفض العدد 5%؟", reference=ref)
        case = answer["scenario"]
        self.assertEqual((case["year"], case["actual"], case["value"]), (2030, 46199, 43889))
        self.loader.assert_called_once()
        pd.testing.assert_frame_equal(df, original)

    def test_scenario_rounds_the_result_once_and_handles_zero_and_large_increases(self):
        from src.agent import decision_loop

        table = evidence.TurnTables()["phc_workforce_annual"]
        for actual, bp, count in ((5, 1000, 6), (5, -1000, 5), (5, -10000, 0), (5, 0, 5),
                                  (0, 200, 0), (100, 12500, 225), (5000, 1, 5001)):
            table.loc[table.year.eq(2024), WF] = actual
            result = decision_loop.run_agent(intent="what_if", target=WF, year=2024, basis_points=bp,
                                             primary_kpis={"phc_workforce_annual": table})
            self.assertEqual(result.status, "scenario")
            self.assertEqual([s.tool for s in result.trace], ["get_actual", "apply_scenario"])
            self.assertEqual(result.scenario.value, count)
            self.assertEqual(result.scenario.difference + actual, count)
            self.assertIsNone(result.forecast)
        self.model.assert_not_called()

    def test_scenario_blocks_injected_counts_and_model_operations(self):
        from src.agent import decision_loop

        for field in ("actual", "scenario", "basis_points"):
            status, _ = request("/api/chat", {"question": "What if it increased by 5%?", field: 1234})
            self.assertEqual(status, 422)
        self.reply("what_if", IP, 2024)
        self.assertEqual(self.ask(INPATIENTS, status=503)["error"], "agent")
        with patch.object(decision_loop, "_load_data") as db:
            for invalid in (None, False, 10.5, -10001, 1000000, "50"):
                result = decision_loop.run_agent(intent="what_if", target=IP, year=2024, basis_points=invalid)
                self.assertEqual(result.status, "needs_clarification")
            self.assertEqual(decision_loop.run_agent(intent="actual", target=WF, year=2024,
                                                     basis_points=100).status, "unsupported")
            db.assert_not_called()
        self.loader.assert_not_called()

    def test_scenario_no_sample_or_stale_values_on_database_error(self):
        ref = self.workforce_card()
        self.loader.side_effect = OSError("private db details")
        ans = self.ask("What if it increased by 5%?", reference=ref, status=503)
        self.assertEqual(ans["error"], "data_source")
        self.assertIsNone(ans["report"])
        self.assertIsNone(ans["reference"])
        self.assertNotIn("scenario", ans)
        self.assertNotIn("41,199", ans["text"])
        self.assertNotIn("private", str(ans))

    def test_change_uses_analytics_and_one_load(self):
        self.reply("year_over_year", IP, 2024)
        r = self.ask("How did inpatients in Saudi hospitals change from 2023 to 2024?")["report"]
        self.assertEqual(r["display_pct"], "5.26%")
        self.assertLess(r["change_pct"], 0)
        self.assertTrue(all(p["kind"] == "actual" for p in r["points"]))
        self.loader.assert_called_once()

    def test_comparison_preserves_unrounded_estimate_one_load(self):
        self.reply("compare_next_year", WF, 2024)
        r = self.ask("قارن موظفي مراكز الرعاية الأولية التابعة لوزارة الصحة في 2024 بتوقع 2025")["report"]
        self.assertEqual(r["display_pct"], "8.41%")
        self.assertEqual(r["method"], "historical_mean")
        self.assertEqual(r["points"][-1]["value"], 44665.8)
        self.assertEqual(r["points"][-1]["kind"], "forecast")
        self.assertEqual(r["points"][-2]["kind"], "actual")
        self.loader.assert_called_once()
        self.model.assert_called_once()

    def test_missing_observation_never_becomes_a_forecast(self):
        self.reply("actual", IP, 2025)
        ans = self.ask(INPATIENTS.replace("2024", "2025"))
        self.assertEqual(ans["status"], "unavailable")
        self.assertIsNone(ans["report"])
        self.assertNotIn("3,482,651", ans["text"])

    def test_observation_years_move_independently_for_each_metric(self):
        self.reply("actual", IP, 2025)
        question = INPATIENTS.replace("2024", "2025")
        self.assertEqual(self.ask(question)["status"], "unavailable")
        for name, table in self.loader.return_value.items():
            if name.startswith("inpatients_"):
                table["year"] += 1
        observed = self.ask(question)
        self.assertEqual(observed["status"], "observed")
        last = observed["report"]["points"][-1]
        self.assertEqual((last["year"], last["kind"]), (2025, "actual"))
        self.reply("actual", WF, 2025)
        staff = self.ask("كم عدد العاملين في مراكز الرعاية الأولية التابعة لوزارة الصحة عام ٢٠٢٥؟")
        self.assertEqual(staff["status"], "unavailable")
        self.assertIsNone(staff["report"])
        self.assertIn("2024", staff["text"])
        self.assertEqual(self.loader.call_count, 3)

    def test_uploaded_future_years_shift_the_chart_and_forecast(self):
        for table in self.loader.return_value.values():
            table["year"] += 3
        self.reply("forecast", IP, 2028)
        ans = self.ask("Forecast Saudi hospital inpatients in 2028.")
        self.assertEqual(ans["status"], "forecasted")
        report = ans["report"]
        self.assertFalse(report["comparison"])
        self.assertEqual(report["history_end_year"], 2027)
        self.assertEqual([p["year"] for p in report["points"]], list(range(2023, 2029)))
        self.assertEqual(report["points"][-1]["display"], "3,482,651")
        self.loader.assert_called_once()

    def test_model_down_and_database_down_do_not_leak_errors_or_samples(self):
        conn = self.model.return_value
        conn.request.side_effect = OSError("secret endpoint detail")
        ans = self.ask(INPATIENTS, status=503)
        self.assertEqual(ans["error"], "local_model")
        self.assertNotIn("secret", str(ans))
        self.assertIsNone(ans["report"])
        self.loader.assert_not_called()
        conn.request.side_effect = None
        self.reply("actual", IP, 2024)
        self.loader.side_effect = OSError("secret connection detail")
        ans = self.ask(INPATIENTS, status=503)
        self.assertEqual(ans["error"], "data_source")
        self.assertNotIn("secret", str(ans))
        self.assertNotIn("3,630,334", ans["text"])
        self.assertIsNone(ans["report"])

    def test_invalid_model_output_and_wrong_data_are_not_charted(self):
        self.reply("bad_intent", IP, 2024)
        self.assertIsNone(self.ask(INPATIENTS, status=503)["report"])
        self.loader.assert_not_called()
        self.reply("actual", IP, 2024)
        self.loader.return_value["inpatients_total"]["unit"] = "percent"
        self.assertIsNone(self.ask(INPATIENTS, status=503)["report"])

    def test_invalid_requests_are_rejected_without_echo_or_model_call(self):
        for body in ({"question": "  "}, {"question": "x" * 601}, {"question": 123},
                     {"question": "sensitive", "target": IP}, {"question": "hi", "context": "bad"}):
            status, data = request("/api/chat", body)
            self.assertEqual(status, 422)
            self.assertNotIn(b"sensitive", data)
        self.assertEqual(request("/api/chat", {"question": STAFF}, "https://other.invalid")[0], 403)
        self.model.assert_not_called()
        self.loader.assert_not_called()

    def test_store_is_bounded_and_discards_expired_questions(self):
        with patch.object(main, "monotonic", return_value=100.0) as clock:
            store = main.PendingChats(ttl=10, capacity=1)
            older = store.save(AgentSession())
            newer = store.save(AgentSession())
            self.assertIsNone(store.take(older))
            clock.return_value = 111.0
            self.assertIsNone(store.take(newer))
