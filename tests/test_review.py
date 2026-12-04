import json
import tempfile
import unittest
from pathlib import Path

from bursa_reverseindex.resolution.documents import Document
from bursa_reverseindex.resolution.review import (
    NONE,
    Candidate,
    ReviewJob,
    answer_schema,
    build_messages,
    judge,
    run_jobs,
)
from bursa_reverseindex.resolution.review_store import ACCEPTED, accepted_reviews, read_records
from bursa_reverseindex.system_calls.llm import LlmUnavailable

JMR = Candidate("JMR CONGLOMERATION", "JMR CONGLOMERATION BERHAD", 2, 0, False, True, False)
OSK = Candidate("OSK INVESTMENT", "OSK INVESTMENT BERHAD", 1, 0, False, False, False)
FGV = Candidate("FELDA GLOBAL VENTURES HOLDINGS", "FELDA GLOBAL VENTURES HOLDINGS BERHAD", 0, 0, True, False, True)
TEXT = "NOTICE OF EXTRAORDINARY GENERAL MEETING\nJMR Conglomeration Berhad\nAdviser: OSK Investment Berhad"
DOCUMENT = Document("0-29999/20799/GM/Notice of EGM.pdf", 20799, "GM", ("EA_GM",), "Notice of EGM.pdf", 10, False)


def reply(company: str, evidence: str, confidence: str = "high") -> str:
    return json.dumps({"evidence": evidence, "company": company, "confidence": confidence})


class JudgeTest(unittest.TestCase):
    def test_accepts_quoted_owner(self):
        verdict = judge(reply(JMR.name, "JMR Conglomeration Berhad"), [JMR, OSK], TEXT, {})
        self.assertEqual((verdict.verdict, verdict.core), (ACCEPTED, "JMR CONGLOMERATION"))

    def test_rejects_quote_missing_from_text(self):
        verdict = judge(reply(JMR.name, "Annual report of JMR Conglomeration Berhad 2010"), [JMR, OSK], TEXT, {})
        self.assertEqual(verdict.verdict, "quote_not_found")

    def test_rejects_quote_that_does_not_name_the_pick(self):
        verdict = judge(reply(OSK.name, "NOTICE OF EXTRAORDINARY GENERAL MEETING"), [JMR, OSK], TEXT, {})
        self.assertEqual(verdict.verdict, "quote_misses_name")

    def test_learned_short_name_counts_as_naming(self):
        shown = "Notification of email address\nFGV - Notification Email.pdf"
        aliases = {"FGV": FGV.core}
        verdict = judge(reply(FGV.name, "FGV - Notification Email"), [FGV], shown, aliases)
        self.assertEqual(verdict.verdict, ACCEPTED)

    def test_none_low_confidence_and_garbage(self):
        self.assertEqual(judge(reply(NONE, "unclear"), [JMR], TEXT, {}).verdict, "none")
        self.assertEqual(judge(reply(JMR.name, "JMR Conglomeration Berhad", "low"), [JMR], TEXT, {}).verdict, "unsure")
        self.assertEqual(judge("not json", [JMR], TEXT, {}).verdict, "bad_answer")
        self.assertEqual(judge(reply("SOMEONE ELSE", "x"), [JMR], TEXT, {}).verdict, "bad_answer")


class PromptTest(unittest.TestCase):
    def test_messages_show_filename_category_and_candidates(self):
        user = build_messages(DOCUMENT, "ocr", TEXT, [JMR, OSK])[1]["content"]
        self.assertIn("Filename: Notice of EGM.pdf", user)
        self.assertIn("GM (general meeting", user)
        self.assertIn("read by OCR", user)
        self.assertIn("1. JMR CONGLOMERATION BERHAD: named 2 times", user)
        self.assertIn("around the same time", user)

    def test_schema_limits_answer_to_candidates(self):
        schema = answer_schema([JMR, OSK])
        self.assertEqual(schema["properties"]["company"]["enum"], [JMR.name, OSK.name, NONE])
        self.assertEqual(schema["required"], ["evidence", "company", "confidence"])


class RunJobsTest(unittest.TestCase):
    def test_records_answers_and_skips_documents_without_candidates(self):
        calls = []

        def ask(messages, schema):
            calls.append(schema)
            return reply(JMR.name, "JMR Conglomeration Berhad")

        empty = Document("0-29999/1/GA/blank.pdf", 1, "GA", ("EA_GA",), "blank.pdf", 1, False)
        with tempfile.TemporaryDirectory() as folder:
            store = Path(folder) / "llm_review.tsv"
            jobs = [ReviewJob(DOCUMENT, "pdftotext", TEXT, [JMR, OSK]), ReviewJob(empty, "ocr", "", [])]
            tally = run_jobs(jobs, ask, store, "test-model", {})
            self.assertEqual((tally[ACCEPTED], tally["no_candidates"], len(calls)), (1, 1, 1))
            self.assertEqual(accepted_reviews(store), {DOCUMENT.relpath: "JMR CONGLOMERATION"})
            self.assertEqual(len(read_records(store)), 2)

    def test_stops_after_repeated_failures_without_recording(self):
        def ask(messages, schema):
            raise LlmUnavailable("connection refused")

        with tempfile.TemporaryDirectory() as folder:
            store = Path(folder) / "llm_review.tsv"
            jobs = [ReviewJob(DOCUMENT, "pdftotext", TEXT, [JMR])] * 9
            tally = run_jobs(jobs, ask, store, "test-model", {})
            self.assertEqual(tally["failed"], 5)
            self.assertEqual(read_records(store), [])


if __name__ == "__main__":
    unittest.main()
