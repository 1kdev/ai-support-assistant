"""Grounds of a reply, project-scoped rules and knowledge gaps. Run: python -m unittest discover tests. Fictional data, no network."""
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import app as web                                          # noqa: E402
import config                                              # noqa: E402
from support import feedback, grounds, prompt_builder as pb, report, stale      # noqa: E402

SRC = "### Plans\nThe Plus plan includes 5 hubs.\nThe thermostat is not available in the Basic plan."
BLOCK = '<grounds>\nF | "The Plus plan includes 5 hubs"\nN | the price of a sixth hub\n</grounds>\nPlus includes 5 hubs.'
TOKENS = {"prompt_tokens": 1, "completion_tokens": 1, "cached_tokens": 0, "cost": 0.0}


class Block(unittest.TestCase):
    def test_split_and_broken_block(self):
        text, lines = grounds.split(BLOCK)
        self.assertEqual((text, len(lines)), ("Plus includes 5 hubs.", 2))
        self.assertEqual(grounds.split("Just a reply."), ("Just a reply.", []))
        self.assertEqual(grounds.split('<grounds>\nF | "a fact here"\nThe reply.')[0], "The reply.")

    def test_stream_never_shows_the_block(self):
        for size in (1, 3, 7, 200):
            s = grounds.Stream()
            self.assertEqual("".join(s.feed(BLOCK[i:i + size]) for i in range(0, len(BLOCK), size)), "Plus includes 5 hubs.")

    def test_quotes_are_checked(self):
        check = lambda line: grounds.check([line], SRC)
        self.assertEqual(check('F | "The Plus plan includes 5 hubs"')["facts"], ["The Plus plan includes 5 hubs"])
        self.assertTrue(check('F | "The Plus plan includes 7 hubs"')["bad"])
        self.assertTrue(check('F | "The thermostat is available in the Basic plan"')["bad"])
        self.assertFalse(check("D | a guess")["derived"][0]["ok"])


class Prompt(unittest.TestCase):
    def build(self, **kw):
        messages, *_ = pb.build_messages("chat", "nestly", "Nestly", "How many hubs can I add?", full=True, language="English", with_grounds=True, **kw)
        return messages[0]["meta"]["corpus"], messages[1]["content"]

    def test_note_only_without_operator_note(self):
        corpus, text = self.build()
        self.assertIn("GROUNDS (hidden", text)
        self.assertIn(f"is exactly {config.UNKNOWN_MARK}", text)
        self.assertNotIn("How many hubs can I add?", corpus)
        self.assertNotIn("GROUNDS (hidden", self.build(note="say five")[1])

    def test_project_without_a_section_gets_common_articles_only(self):
        with mock.patch.object(pb, "kb_full_text", lambda g: "## ОБЩЕЕ\n### Login\nCommon text.\n## STEPUP\n### Steps\nStepUp text."):
            self.assertEqual([c["section"] for c in pb.kb_chunks("apps", "SleepWell")], ["ОБЩЕЕ"])
            self.assertEqual(len(pb.kb_chunks("apps", "StepUp")), 2)


class Gaps(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory(); self.addCleanup(d.cleanup)
        rules = Path(d.name) / "learned.md"
        for obj, name, value in ((feedback, "RULES_FILE", rules), (pb, "LEARNED_FILE", rules), (report, "GAPS_FILE", Path(d.name) / "gaps.json")):
            p = mock.patch.object(obj, name, value); p.start(); self.addCleanup(p.stop)

    def test_fact_stays_with_its_project(self):
        feedback.add_fact("StepUp", "The step goal can be set from 1,000 to 50,000 steps")
        self.assertIn("50,000", pb.learned_rules("apps", "chat", "StepUp"))
        self.assertEqual(pb.learned_rules("apps", "chat", "SleepWell"), "")
        feedback.add_fact("StepUp", "Premium can be shared with 4 family members", whole_group=True)
        self.assertIn("family", pb.learned_rules("apps", "chat", "SleepWell"))
        self.assertEqual(feedback.rules()[0]["projects"], ["StepUp"])

    def test_repeated_gap_is_counted_and_closed(self):
        for _ in range(2):
            report.add_missing("chat", "Nestly", "q", ["the price of a sixth hub"])
        gap, = report.missing()
        self.assertEqual(gap["count"], 2)
        self.assertTrue(report.close_missing(gap["id"]))
        self.assertEqual(report.missing(), [])


class Answer(unittest.TestCase):
    def test_model_stream_hides_and_returns_the_block(self):
        def fake(messages, **kw):
            for i in range(0, len(BLOCK), 5):
                yield ("delta", BLOCK[i:i + 5])
            yield ("end", BLOCK, dict(TOKENS), "m")
        shown, notes = "", []
        with mock.patch.object(web.llm_client, "ask_stream", fake):
            gen = web._model_stream([], "chat", "s", True, notes=notes)
            while True:
                try:
                    shown += next(gen)[1]
                except StopIteration as stop:
                    answer = stop.value[0]
                    break
        self.assertEqual((shown, answer, len(notes)), ("Plus includes 5 hubs.", "Plus includes 5 hubs.", 2))


class Screens(unittest.TestCase):
    def test_stale_flag_carries_the_current_article(self):
        entry = {"id": "e1", "question": "How to stop?", "answer": "Press Stop.", "mode": "chat", "group": "apps"}
        flag = {"id": "s1", "entry_id": "e1", "t": 1, "status": "open", "related": [{"key": "k", "title": "t", "score": 70}]}
        with tempfile.TemporaryDirectory() as d, mock.patch.object(stale, "FILE", Path(d) / "s.json"), mock.patch.object(stale.cache, "list_entries", lambda: [entry]), \
                mock.patch.object(stale, "_current", lambda: {"k": {"title": "t", "group": "apps", "text": "Topic: x\nRU: Стоп.\nEN: Press Stop.\nOperator note: n"}}):
            stale._save({"chunks": {}, "scanned": 1, "flags": [flag]})
            row = stale.open_flags()[0][0]
        self.assertEqual((row["source"], row["source_ru"]), ("Press Stop.", "Стоп."))

    def test_new_interface_strings_are_translated(self):
        root = Path(__file__).resolve().parent.parent
        js, ru = (root / "static/app/app.js").read_text("utf-8"), (root / "static/common/i18n/ru.app.js").read_text("utf-8")
        for name in ("shortList", "loadEditsSection", "loadStalePane", "showGrounds", "loadReportPane"):
            body = js.split("function " + name, 1)[1].split("\n}\n", 1)[0]
            for key in re.findall(r'\bt\(("(?:[^"\\]|\\.)*")', body):
                self.assertTrue(json.dumps(json.loads(key), ensure_ascii=False) + ":" in ru or key + ":" in ru, key)


if __name__ == "__main__":
    unittest.main()
