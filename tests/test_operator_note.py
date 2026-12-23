"""The operator note ("// ...") sets the whole reply. Run: python -m unittest discover tests. Fictional data, no network."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from unittest import mock

from services import llm_client                          # noqa: E402
from support import prompt_builder as pb                  # noqa: E402

CLIENT = "Hi\nI can not connect my thermostat, despite having a Plus subscription"
NOTE = "apologize, say we are working on a fix and will write when it is solved"


class OperatorNote(unittest.TestCase):
    def prompt(self, mode, note, **kw):
        messages, *_ = pb.build_messages(mode, "nestly", "Nestly", CLIENT, full=True, language="English", note=note, kind="problem", **kw)
        content = messages[-1]["content"]
        return content if isinstance(content, str) else content[0]["text"]

    def test_note_is_split_from_client_text(self):
        self.assertEqual(pb.split_operator_note(CLIENT + "\n\n// " + NOTE), (CLIENT, NOTE))

    def test_scope_is_after_every_competing_rule(self):
        for mode in ("chat", "email"):
            text = self.prompt(mode, NOTE, images=["data:image/png;base64,AA=="])
            self.assertEqual(text.count(pb.NOTE_SCOPE), 1)
            for earlier in (NOTE, "REPLY LENGTH", "SEVERAL QUESTIONS", "OPENING AND SCOPE"):
                if earlier in text:
                    self.assertLess(text.index(earlier), text.index(pb.NOTE_SCOPE), (mode, earlier))

    def test_no_scope_without_note(self):
        self.assertNotIn(pb.NOTE_SCOPE, self.prompt("email", ""))

    def test_complete_note_goes_without_knowledge_base(self):
        ranked = {"chunks": [], "scripts": [], "searchable": [], "saved": [], "scores": [], "stats": None}
        with mock.patch.object(pb, "select_knowledge", return_value=("KBTEXT " * 50, "SCRIPTTEXT", None, [], [], [])), \
                mock.patch.object(pb, "select_rules", return_value=("- ALWAYSRULE", "- TOPICRULE")), mock.patch.object(pb, "select_guide", return_value="GUIDETEXT"):
            build = lambda note, lean: str(pb.build_messages("chat", "nestly", "Nestly", CLIENT, language="English", note=note, ranked=ranked, lean=lean)[0])
            lean, usual, no_note = build(NOTE, True), build(NOTE, False), build("", True)
        for word in ("KBTEXT", "SCRIPTTEXT", "TOPICRULE"):
            self.assertNotIn(word, lean)
            self.assertIn(word, usual)
            self.assertIn(word, no_note)                 # without a note the base is always needed
        self.assertIn("ALWAYSRULE", lean)

    def check(self, note, reply="OK"):
        with mock.patch.object(llm_client, "ask", return_value=(reply, {})) as ask:
            out = llm_client.verify_answer("Pausing a routine stops its devices.", CLIENT, note, "Pausing a routine stops devices.\n\n" + "Other words here. \n\n" * 9000,
                                           "- Never promise contact.\n" * 2000, suspects=("77 days",))
        return out[0], "\n".join(m["content"] for m in ask.call_args[0][0])

    def test_check_is_small(self):
        _, with_note = self.check(NOTE)
        self.assertLess(len(with_note), 3000)
        self.assertNotIn("Never promise contact", with_note)        # with the rules the check argued with the note
        _, usual = self.check("")
        self.assertLess(len(usual), 15000)
        self.assertIn("Pausing a routine stops devices.", usual)
        self.assertIn("77 days", usual)
        self.assertEqual(self.check(NOTE, "- the draft misses the apology")[0], ["the draft misses the apology"])

    def test_goal_reads_note_kind(self):
        for line, full in (("NOTE: full", True), ("NOTE: hint", False), ("", False)):
            with mock.patch.object(llm_client, "ask", return_value=("KIND: problem\nGOAL: connect\nSEARCH: x\n" + line, {})):
                self.assertIs(llm_client.client_goal("", "", CLIENT, NOTE)[5], full)


if __name__ == "__main__":
    unittest.main()
