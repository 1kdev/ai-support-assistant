"""Numbered questions, Hindi in Latin letters and projects.json in backups. Run: python -m unittest discover tests
Fictional data only, no network: the model is replaced with ready answers."""
import json
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config                                            # noqa: E402

_DATA = tempfile.TemporaryDirectory()
config.DATA_DIR = Path(_DATA.name)                       # the app writes to data/ on import: the real folder stays untouched
import app as web                                        # noqa: E402
from services import backup, llm_client                  # noqa: E402
from support import checks, projects, prompt_builder as pb       # noqa: E402

HINGLISH = pb.guess_language("mera thermostat connect nahi ho raha hai, kya karu bhai")[0]
QUESTION = "1. Is the Starter plan free?\n2. When is the next release?\n3. How do I invite my wife?"
TOKENS = {"prompt_tokens": 100, "completion_tokens": 10, "cached_tokens": 0, "cost": 0.0}


def email(second):
    return ("Hello,\n\nThank you for reaching out to Nestly support! My name is Alex.\n\n"
            "We have received your inquiry regarding your home, and we would be happy to assist you.\n\n"
            f"1. Yes, the Starter plan is free.\n{second}3. Open Settings, tap Members and send an invitation.\n\n"
            "You can find step-by-step guides in our Help Center at https://help.nestly.example/.\n\n"
            "If you have any other questions, just reply to this email.")


class Lists(unittest.TestCase):
    def test_no_bare_numbers(self):
        for fn, text in ((checks.strip_hedge, "I can't confirm the exact release date."),
                         (checks.strip_handoff, "We have forwarded your request to the developers.")):
            self.assertNotRegex(fn(email(f"2. {text}\n")), r"(?m)^2\.\s*$")
            self.assertNotIn(text, fn(email(f"2. Updates are free. {text}\n")))      # only the phrase goes, the item stays

    def test_counting(self):
        self.assertEqual(checks.count_items(QUESTION), 3)
        self.assertEqual(checks.count_items("I bought 2 plugs.\n5 GHz does not work"), 0)
        self.assertEqual(checks.missing_items("1. Yes.\n2.\n3. Open Settings", 3), [2])
        self.assertEqual(checks.missing_items("1. Yes.\n2) No.\n3. Open Settings", 3), [])

    def test_prompt(self):
        def text(q):
            return str(pb.build_messages("email", "nestly", "Nestly", q, ranked=False)[0])
        self.assertIn("exactly 3 numbered answers", text(QUESTION))
        self.assertNotIn("NUMBERED QUESTIONS", text("Is it free?\n\nScreenshot content (rough):\n" + QUESTION))
        self.assertGreater(pb.answer_tokens("email", 12), pb.answer_tokens("email"))

    def run_email(self, first, second):
        """The whole path of an answer; returns (answer, how many times the model was asked to complete the list)."""
        asked = []

        def ask(messages, **kw):
            if "has no answer for question number(s)" in str(messages[-1]["content"]):
                asked.append(messages[-1]["content"])
                if isinstance(second, Exception):
                    raise second
                return second, dict(TOKENS)
            return "ok", dict(TOKENS)

        def stream(messages, **kw):
            yield ("delta", first)
            yield ("end", first, dict(TOKENS), "stub")

        with mock.patch.object(llm_client, "ask", ask), mock.patch.object(llm_client, "ask_stream", stream), \
                mock.patch.object(llm_client, "client_goal", lambda *a, **k: ("", "", None, "question", "")), \
                mock.patch.object(pb, "rank_knowledge", lambda *a, **k: None), mock.patch.object(config, "VERIFY_ANSWERS", False):
            events = list(web._answer_events({"mode": "email", "project": "Nestly", "question": QUESTION}))
        return events[-1][1]["answer"], asked

    def test_missing_answer_is_requested_once(self):
        done = email("2. The date of the next release is not announced.\n")
        answer, asked = self.run_email(email(""), done)
        self.assertEqual(len(asked), 1)
        self.assertIn("number(s) 2 of", asked[0])
        self.assertIn("2. The date of the next release", answer)

    def test_complete_answer_costs_nothing(self):
        self.assertEqual(self.run_email(email("2. It is not announced.\n"), "")[1], [])

    def test_bad_completion_is_ignored(self):
        for bad in ("", config.UNKNOWN_MARK, llm_client.LLMError("down")):
            self.assertIn("1. Yes, the Starter plan is free.", self.run_email(email(""), bad)[0])


class Hindi(unittest.TestCase):
    def test_latin_letters_stay_latin(self):
        for start in ("Hello,", "नमस्ते,", "Namaste,"):
            for name in ("Alex", "एलेक्स"):
                out = checks.localize_email(f"{start}\n\nMera naam {name} hai.\n\nThermostat restart kijiye.", HINGLISH)
                self.assertEqual(out, "Namaste,\n\nMera naam Alex hai.\n\nThermostat restart kijiye.")

    def test_other_languages_as_before(self):
        self.assertEqual(checks.localize_email("Hello,\n\nAlex", "Hindi"), "नमस्ते,\n\nएलेक्स")
        self.assertEqual(checks.localize_email("Hello,\n\nAlex", "Spanish"), "Hola,\n\nAlex")


class ProjectsInBackup(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.file = self.root / "projects.json"
        self.good = projects.FILE.read_text(encoding="utf-8")
        self.file.write_text(self.good, encoding="utf-8")
        for name, value in (("BASE_DIR", self.root), ("BACKUP_DIR", self.root / "backups")):
            p = mock.patch.object(config, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def test_saved_and_restored(self):
        name = backup.create()["name"]
        self.file.write_text("{}", encoding="utf-8")
        backup.restore(name)
        self.assertEqual(self.file.read_text(encoding="utf-8"), self.good)

    def test_damaged_file_is_not_restored(self):
        (self.root / "backups").mkdir()
        for i, bad in enumerate((b"{}", b"not json", b"\xff\xfe", b"[]", json.dumps({"groups": {}}).encode())):
            name = f"backup-20260101-00000{i}.zip"
            with zipfile.ZipFile(self.root / "backups" / name, "w") as z:
                z.writestr("projects.json", bad)
                z.writestr("app.py", "foreign")
            backup.restore(name)
            self.assertEqual(self.file.read_text(encoding="utf-8"), self.good)
            self.assertFalse((self.root / "app.py").exists())

    def test_old_backup_without_the_file(self):
        (self.root / "backups").mkdir()
        with zipfile.ZipFile(self.root / "backups" / "backup-20260101-000000.zip", "w") as z:
            z.writestr("rules/role.md", "old")
        backup.restore("backup-20260101-000000.zip")
        self.assertEqual(self.file.read_text(encoding="utf-8"), self.good)


if __name__ == "__main__":
    unittest.main()
