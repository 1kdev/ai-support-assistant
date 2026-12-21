"""Request size, rule selection and the draft check. Run: python -m unittest discover tests
Fictional data only, no network: vectors are replaced with sets of words."""
import re
import sys
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config                                            # noqa: E402

_DATA = tempfile.TemporaryDirectory()
config.DATA_DIR = Path(_DATA.name)                       # the app writes to data/ on import: the real folder stays untouched
import app as web                                        # noqa: E402
from support import checks, kb_search, prompt_builder as pb      # noqa: E402

FACT_PAUSE = "FACT: Pausing an automation keeps all of its schedules."
BEHAVE = "Never promise a release date to the client."
LINKED = "FACT: The firmware limit in the firmware article is outdated, the correct limit is 77."


def words(text):
    return set(re.findall(r"[a-z]{4,}", text.lower()))


def overlap(a, b):
    return len(words(a) & words(b)) / (1 + len(words(b)))


class PromptSize(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = Path(self.tmp.name)
        for d in ("rules", "kb", "scripts", "examples"):
            (root / d).mkdir()
        # 300 unrelated rules: without selection the request would be huge
        filler = [f"- [nestly:all] FACT: Topic{chr(97 + i % 26)}{chr(97 + i // 26)} filler {'unrelated words ' * 15}" for i in range(300)]
        self.learned = root / "rules" / "learned.md"
        self.learned.write_text("\n".join([f"- [all:all] {BEHAVE}", f"- [all:all] {BEHAVE}", f"- [nestly:all] {FACT_PAUSE}",
                                           f"- [nestly:all] {LINKED}", "- [apps:all] FACT: other group secret fact."] + filler), encoding="utf-8")
        (root / "rules" / "app_nestly.md").write_text(
            "# GUIDE\nIntro.\n\n## 1. Pause\nPausing an automation: Options.\n\n" +
            "\n\n".join(f"## {i}. Section{i}\n" + "other text " * 200 for i in range(2, 12)), encoding="utf-8")
        (root / "kb" / "nestly.md").write_text(
            "### Pausing\nHow to pause an automation.\n\n### Firmware\nThe firmware article: the limit is 5. Pause.\n\n### Other\nNothing here.", encoding="utf-8")
        self.known = None                                # None: all vectors are computed
        patches = [mock.patch.object(pb, "RULES_DIR", root / "rules"), mock.patch.object(pb, "KB_DIR", root / "kb"),
                   mock.patch.object(pb, "SCRIPTS_DIR", root / "scripts"), mock.patch.object(pb, "EXAMPLES_DIR", root / "examples"),
                   mock.patch.object(pb, "LEARNED_FILE", self.learned), mock.patch.object(pb, "_warm_soon", lambda: None),
                   mock.patch.object(pb.cache, "list_entries", lambda *a, **k: []),
                   mock.patch.object(kb_search, "indexed", lambda t: [x for x in t if self.known is None or x in self.known]),
                   mock.patch.object(kb_search, "indexed_scores", lambda t, o: {x: max((overlap(x, y) for y in o), default=0) for x in t}),
                   mock.patch.object(kb_search, "rank", lambda q, t: ([overlap(q, x) for x in t], {"prompt_tokens": 0, "cost": 0.0}))]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)
        self.addCleanup(self.tmp.cleanup)

    def build(self, question="Pausing my automation: what happens with schedules?", **kw):
        messages, _, _ = pb.build_messages("chat", "nestly", "Nestly", question, language="English", **kw)
        return messages, messages[0]["content"] + messages[1]["content"]

    def test_size_does_not_grow_with_rules(self):
        everything = len(pb.learned_rules("nestly", "chat"))
        _, text = self.build()
        empty = self.learned.read_text(encoding="utf-8")
        self.learned.write_text("", encoding="utf-8")
        _, without = self.build()
        self.learned.write_text(empty, encoding="utf-8")
        self.assertGreater(everything, 60000)
        limit = config.RULES_BUDGET + config.RULES_LINKED_BUDGET + 2000
        self.assertLess(len(text) - len(without), limit)

    def test_needed_rules_stay(self):
        messages, text = self.build()
        self.assertIn(FACT_PAUSE, text)
        self.assertEqual(text.count("- " + BEHAVE), 1)    # a behaviour rule is always there, the duplicate is removed
        self.assertNotIn("other group secret", text)
        self.assertIn("## 1. Pause", text)
        fixed, topic = messages[0]["meta"]["rules"]
        self.assertIn(BEHAVE, fixed)
        self.assertIn(FACT_PAUSE, topic)

    def test_article_comes_with_its_correction(self):
        with mock.patch.object(config, "RULES_BUDGET", 0):
            _, text = self.build()
        self.assertIn("### Firmware", text)
        self.assertIn(LINKED, text)

    def test_new_rule_without_vector_is_sent(self):
        self.known = set(pb._extra_texts("nestly")) - {"FACT: Brand new fact about zebras."}
        with self.learned.open("a", encoding="utf-8") as f:
            f.write("\n- [nestly:all] FACT: Brand new fact about zebras.")
        self.assertIn("Brand new fact about zebras", self.build()[1])

    def assert_small(self):
        _, text = self.build()
        self.assertLess(text.count("filler unrelated"), 60)      # of 300 unrelated ones
        self.assertIn(FACT_PAUSE, text)
        self.assertIn(BEHAVE, text)
        self.assertIn("## 1. Pause", text)

    def test_index_not_ready_after_update(self):
        for ready in (set(), set(pb._extra_texts("nestly")[-15:])):      # nothing or only a part is indexed
            self.known = ready
            self.assert_small()

    def test_search_down_and_index_not_ready(self):
        def down(*a):
            raise kb_search.SearchError("down")
        for ready in (None, set()):
            self.known = ready
            with mock.patch.object(kb_search, "rank", down):
                self.assert_small()

    def test_without_search_nothing_is_lost(self):
        _, text = self.build(ranked=False)
        for line in set(pb.learned_rules("nestly", "chat").split("\n")):
            self.assertIn(line, text)
        self.assertIn(pb.app_guide("nestly"), text)

    def test_fixed_part_does_not_depend_on_question(self):
        a, b = self.build()[0], self.build("How does firmware work?")[0]
        cut = lambda m: m[0]["content"][:m[0]["cache_split"]]
        self.assertEqual(cut(a), cut(b))
        self.assertEqual(a[0]["meta"]["rules"][0], b[0]["meta"]["rules"][0])


class Breakdown(unittest.TestCase):
    def test_parts_add_up_to_total(self):
        parts = web._full_parts([["A", 600], ["B", 400]], 2000, 1500, 4000)
        self.assertEqual(sum(n for _, n in parts), 4000)
        self.assertIn(["Draft check", 1500], parts)


class DraftFacts(unittest.TestCase):
    SOURCE = ('Tap "Add new account" in Settings > Invite friends. Plan costs $9.99 per month. Refunds take 14 days. '
              "Write to help@example.com or see https://example.com/help/.")

    def lost(self, answer):
        return checks.unsupported_facts(answer, self.SOURCE)

    def test_supported(self):
        for a in ("Thanks for reaching out. What would you like to know?",
                  "1. Open Settings > Invite friends.\n2. Tap “Add new account”.\nIt costs $9.99 per month, a refund takes 14 days.",
                  "See https://example.com/help or write to help@example.com.", "Gracias. El plan cuesta 9.99."):
            self.assertEqual(self.lost(a), [], a)

    def test_invented(self):
        for a, bad in (("It costs $8.99 per month.", "8.99"), ("A refund takes 14 hours.", "14 hours"), ('Tap "Delete hub".', "delete hub"),
                       ("Open Settings > Billing.", "billing"), ("See https://example.com/refund", "example.com/refund"), ("El plan cuesta 19.", "19")):
            self.assertTrue(any(bad in x for x in self.lost(a)), (a, self.lost(a)))

    def test_approved_base(self):
        base = "See https://example.com/pricing. Fee is 55 dollars."
        self.assertEqual(checks.unsupported_facts("See https://example.com/pricing", self.SOURCE, base), [])
        self.assertTrue(checks.unsupported_facts("Fee is 55 dollars.", self.SOURCE, base))       # a number from an article the model did not see

    def test_when_model_is_called(self):
        msgs = [{"role": "system", "content": self.SOURCE},
                {"role": "user", "content": "OPERATOR FEEDBACK ON SIMILAR QUESTIONS: Bad reply: wait 77 days\n\nProject: Nestly"}]
        why = lambda answer, note="", kind="question": web._why_verify(msgs, answer, note, kind)
        self.assertEqual(why("It costs $9.99 per month."), "")
        self.assertIn("77", why("Wait 77 days."))                # a number from an earlier bad reply is not a source
        self.assertTrue(why("Thank you.", note="offer help"))
        self.assertTrue(why("Thank you.", kind="loss"))
        with mock.patch.object(config, "VERIFY_ALWAYS", True):
            self.assertTrue(why("Thank you."))


class EmbedWait(unittest.TestCase):
    def test_gives_up_after_limit(self):
        create = lambda **k: time.sleep(1.5)
        client = SimpleNamespace(with_options=lambda **k: SimpleNamespace(embeddings=SimpleNamespace(create=create)))
        with mock.patch.object(config, "EMBED_WAIT", 0.3):
            started = time.monotonic()
            with self.assertRaises(kb_search.SearchError):
                kb_search._embed_hedged(client, ["q"])
        self.assertLess(time.monotonic() - started, 1.0)


if __name__ == "__main__":
    unittest.main()
