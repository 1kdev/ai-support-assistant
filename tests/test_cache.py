"""Answer cache: a question that only looks similar must not get someone else's answer. No network, fictional data."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import config
from support import cache, chat_log, projects, textsub


class Similar(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        patches = [mock.patch.object(config, "ANSWERS_FILE", Path(tmp.name) / "answers.json"),
                   mock.patch.object(config, "CACHE_THRESHOLD", 75), mock.patch.object(config, "CACHE_SEMANTIC", False)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def ask(self, saved, question, model=True, semantic=False):
        config.ANSWERS_FILE.write_text(json.dumps(
            [{"id": str(i), "group": "g", "mode": "chat", "project": "A", "question": q, "answer": q, "date": ""} for i, q in enumerate(saved)]), encoding="utf-8")
        with mock.patch.object(cache, "_same_question", return_value=model) as check, \
                mock.patch.object(config, "CACHE_SEMANTIC", semantic), \
                mock.patch.object(cache.kb_search, "rank", side_effect=lambda q, texts: ([0.99] * len(texts), {})):
            hit = cache.find_similar(question, "g", "chat", "A")
        return hit[0]["question"] if hit else None, check.call_count

    def test_same_question_needs_no_model(self):
        self.assertEqual(self.ask(["How do I turn on dark mode?"], "how do i turn on  Dark mode"), ("How do I turn on dark mode?", 0))

    def test_opposites_never_match(self):
        for a, b in (("How do I turn on dark mode?", "How do I turn off dark mode?"),
                     ("How do I enable the sound alerts", "How do I disable the sound alerts"),
                     ("How can I log in to the app", "How can I log out of the app"),
                     ("Как включить тёмную тему", "Как выключить тёмную тему"),
                     ("Does it work on my iPhone phone", "Does it work on my Android phone"),
                     ("Where is my order 10452?", "Where is my order 10453?"),
                     ("Is version 1.5 supported?", "Is version 15 supported?")):
            for x, y in ((a, b), (b, a)):
                with self.subTest(saved=x, asked=y):
                    self.assertEqual(self.ask([x], y, model=True, semantic=True), (None, 0))

    def test_negation(self):
        self.assertEqual(self.ask(["I can share my account"], "I can't share my account"), (None, 0))
        self.assertEqual(self.ask(["I can share my account"], "I can’t share my account"), (None, 0))

    def test_similar_needs_confirmation(self):
        saved = ["How do I change my home name?"]
        self.assertEqual(self.ask(saved, "How do I change my home names?"), (saved[0], 1))
        self.assertEqual(self.ask(saved, "How do I change my home names?", model=False), (None, 1))

    def test_rejected_entry_is_not_asked_twice(self):
        self.assertEqual(self.ask(["How do I change my home name?"], "How do I change my home names?", model=False, semantic=True), (None, 1))

    def test_right_answer_behind_the_opposite_one(self):
        saved = ["How do I turn off dark mode?", "How do I turn on the dark mode?"]
        self.assertEqual(self.ask(saved, "How do I turn on dark mode?")[0], saved[1])

    def test_symbols_only(self):
        self.assertEqual(self.ask(["???"], "!!!"), (None, 0))



class Projects(unittest.TestCase):
    """Group g: projects Alpha One and Beta. Group solo: one project."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        groups = {"Alpha One": "g", "Beta": "g", "Solo": "solo"}
        for p in (mock.patch.object(config, "ANSWERS_FILE", Path(tmp.name) / "answers.json"),
                  mock.patch.object(chat_log, "FILE", Path(tmp.name) / "chat_log.json"),
                  mock.patch.object(config, "CACHE_SEMANTIC", False),
                  mock.patch.object(projects, "PROJECTS", {n: (g, "") for n, g in groups.items()}),
                  mock.patch.object(projects, "SCRIPT_NAMES", {}), mock.patch.object(projects, "SHARED", set()),
                  mock.patch.object(projects, "group_of", groups.get)):
            p.start()
            self.addCleanup(p.stop)

    def old(self, *items):
        config.ANSWERS_FILE.write_text(json.dumps([{"id": str(i), "group": g, "mode": "chat", "question": q, "answer": a, "date": ""}
                                                   for i, (g, q, a) in enumerate(items)]), encoding="utf-8")

    def find(self, project):
        hit = cache.find_similar("How do I start?", projects.group_of(project), "chat", project)
        return hit and hit[0]["answer"]

    def test_answers_do_not_cross_projects(self):
        cache.add("g", "chat", "How do I start?", "alpha answer", "Alpha One")
        self.assertIsNone(self.find("Beta"))
        cache.add("g", "chat", "How do I start?", "beta answer", "Beta")
        self.assertEqual((self.find("Alpha One"), self.find("Beta")), ("alpha answer", "beta answer"))
        self.assertEqual([e["answer"] for e in cache.for_project(cache.list_entries(), "Beta")], ["beta answer"])

    def test_old_entries(self):
        self.old(("g", "How do I start?", "press start"), ("solo", "How do I start?", "solo answer"))
        self.assertIsNone(self.find("Beta"))
        self.assertEqual(self.find("Solo"), "solo answer")

    def test_assign_from_history_and_names(self):
        self.old(("g", "q1", "from history"), ("g", "q2", "Open AlphaOne first"), ("g", "q3", "Alpha One or Beta"), ("g", "q4", "nothing known"))
        entry = lambda p, a, s: {"id": a, "project": p, "question": "x", "answer": a, "source": s}
        chat_log.FILE.write_text(json.dumps({"chat": {"chats": [{"id": "c", "entries": [
            entry("Beta", "from history", "model"), entry("Alpha One", "from history", "cache")]}]}}), encoding="utf-8")
        self.assertEqual(cache.assign_projects(), 2)
        self.assertEqual({e["question"]: cache.owner(e) for e in cache.list_entries()}, {"q1": "Beta", "q2": "Alpha One", "q3": "", "q4": ""})
        self.assertEqual(cache.assign_projects(), 0)

    def test_operator_sets_project(self):
        self.old(("g", "How do I start?", "press start"))
        cache.update("0", project="Solo")
        self.assertIsNone(self.find("Beta"))
        cache.update("0", project="Beta")
        self.assertEqual(self.find("Beta"), "press start")



class Twins(unittest.TestCase):
    """Twin projects: an answer of one fits another after names and links are replaced by code."""
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        items = {"North Bot": ("g", "North Pay"), "SouthBot": ("g", "South Pay"), "West Bot": ("g", "West Pay")}
        for p in (mock.patch.object(config, "ANSWERS_FILE", Path(tmp.name) / "answers.json"),
                  mock.patch.object(config, "CACHE_SEMANTIC", False), mock.patch.object(config, "CACHE_THRESHOLD", 75),
                  mock.patch.object(projects, "PROJECTS", items), mock.patch.object(projects, "SHARED", {"g"}),
                  mock.patch.object(projects, "SCRIPT_NAMES", {"SouthBot": "South Helper"}), mock.patch.object(projects, "KB_SECTIONS", {}),
                  mock.patch.object(projects, "PLATFORM_ALIASES", {"North Payments": "North Pay"}), mock.patch.object(projects, "ALIASES", {"North Bot": ("Norbot",)}),
                  mock.patch.object(projects, "EMAILS", {"North Pay": "help@np.example", "South Pay": "care@southpay.example"}),
                  mock.patch.object(projects, "CONTACTS", {"North Pay": "northpay.example/help/", "South Pay": "help.southpay.example/"}),
                  mock.patch.object(projects, "group_of", lambda n: items[n][0]), mock.patch.object(projects, "platform_of", lambda n: items[n][1])):
            p.start()
            self.addCleanup(p.stop)

    def to(self, answer, project="SouthBot"):
        return textsub.transfer(answer, project)

    def test_names_and_contacts_are_replaced(self):
        self.assertEqual(self.to("North Bot works with northpay. Ask North Pay support: https://northpay.example/help/. Or mail help@np.example!"),
                         "SouthBot works with South Pay. Ask South Pay support: help.southpay.example/. Or mail care@southpay.example!")
        self.assertEqual(self.to("Norbot uses North Payments, mail old@northpay.example"), "SouthBot uses South Pay, mail care@southpay.example")
        self.assertEqual(self.to("South Helper is free", "North Bot"), "North Bot is free")
        self.assertEqual(self.to("Read https://maker.example/guide first."), "Read https://maker.example/guide first.")

    def test_what_cannot_be_replaced_is_not_served(self):
        for text in ("Tap the green button", "Open Profile > Bonus", "Choose \"Start\" there", "Нажмите кнопку", "1. Open it\n2. Wait",
                     "Pay here: northpay.example/pay/123", "See https://maker.example/north-bot", "North clients are fine",
                     "Get it: https://play.google.com/store/apps/details?id=com.some.tool"):
            with self.subTest(text):
                self.assertIsNone(self.to(text))
        self.assertIsNone(self.to("Ask northpay.example/help/", "West Bot"))      # the platform has no support page

    def test_own_answer_first_and_word_for_word(self):
        own = "Tap Start, see https://any.example/x or a@b.example"
        cache.add("g", "chat", "Is North Bot free?", "North Bot is free on North Pay", "North Bot")
        ask = lambda q, p: (cache.find_similar(q, "g", "chat", p) or [{}])[0]
        hit = ask("Is SouthBot free?", "SouthBot")
        self.assertEqual((hit["answer"], hit["foreign"]), ("SouthBot is free on South Pay", True))
        cache.add("g", "chat", "Is SouthBot free?", own, "SouthBot")
        self.assertEqual(ask("Is SouthBot free?", "SouthBot"), {**ask("Is SouthBot free?", "SouthBot"), "answer": own})
        self.assertEqual(ask("Is North Bot free?", "North Bot")["answer"], "North Bot is free on North Pay")
        self.assertEqual({e["answer"] for e in cache.list_entries()}, {own, "North Bot is free on North Pay"})


if __name__ == "__main__":
    unittest.main()
