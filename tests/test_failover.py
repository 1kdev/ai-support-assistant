"""A provider failure: the retry goes to another one, the operator sees a notification. The real openai client against a fake OpenRouter."""
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock

import config
from services import events, llm_client, models, routing
from support import kb_search

NAMES = {"anthropic": "Anthropic", "google-vertex": "Google", "azure": "Azure"}


class Fake(BaseHTTPRequestHandler):
    """Provider behaviour in server.how: ok, 500, hang, cut (an error in the middle of the stream), drop (connection lost), empty."""

    def log_message(self, *a):
        pass

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        route = body.get("provider") or {}
        skip = route.get("ignore", [])
        queue = [c for c in dict.fromkeys(route.get("order", []) + list(NAMES)) if c not in skip]
        self.server.seen.append(route)
        if not queue:
            return self.reply(404, {"error": {"message": "No endpoints found", "code": 404}})
        code = queue[0]
        how = self.server.how.get(code, "ok")
        if how == "openrouter":                       # OpenRouter moved on to the next one by itself
            code, how = queue[1], "ok"
        if how == "hang":
            time.sleep(1.5)
        if how == "500":
            return self.reply(500, {"error": {"message": "upstream", "code": 500, "metadata": {"provider_name": NAMES[code]}}})
        if how == "402":
            return self.reply(402, {"error": {"message": "no money", "code": 402}})
        if self.path.endswith("/embeddings"):
            return self.reply(200, {"data": [{"index": i, "embedding": [1.0, 0.0], "object": "embedding"} for i in range(len(body["input"]))],
                                    "model": "e", "object": "list", "usage": {"prompt_tokens": 1, "total_tokens": 1}})
        text = "" if how == "empty" else "Answer " + code
        base = {"id": "1", "object": "chat.completion", "created": 1, "model": "m", "provider": NAMES[code]}
        usage = {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}
        if not body.get("stream"):
            return self.reply(200, {**base, "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": text}}], "usage": usage})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        if how == "drop":
            self.send_header("Content-Length", "100000")
        self.end_headers()
        send = lambda o: self.wfile.write(("data: " + json.dumps(o) + "\n\n").encode())
        send({**base, "choices": [{"index": 0, "delta": {"content": text}}]})
        if how == "drop":
            return
        if how == "cut":
            send({**base, "error": {"message": "provider died", "code": 502}, "choices": []})
            return
        send({**base, "choices": [], "usage": usage})
        self.wfile.write(b"data: [DONE]\n\n")

    def reply(self, status, obj):
        raw = json.dumps(obj).encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except OSError:
            pass


class Failover(unittest.TestCase):
    MODEL = "anthropic/test"

    def setUp(self):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Fake)
        self.server.daemon_threads = True
        self.server.how, self.server.seen = {}, []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        rows = [{"slug": s, "name": n, "trouble": False} for s, n in NAMES.items()]
        cfg = dict(API_KEY="test", BASE_URL=f"http://127.0.0.1:{self.server.server_port}", MODEL=self.MODEL, PROVIDER="anthropic", FALLBACK_MODEL="",
                   REQUEST_TIMEOUT=0.6, EMBED_MODEL="e/e", EMBED_WAIT=1.0)
        for p in [mock.patch.object(config, k, v, create=True) for k, v in cfg.items()] + [
                mock.patch.object(models, "_endpoints", {self.MODEL: (time.time(), rows), "e/e": (time.time(), rows)}),
                mock.patch.object(routing, "_down", {}), mock.patch.object(llm_client, "_away", {}), mock.patch.object(llm_client, "_served", {}),
                mock.patch.object(kb_search, "_took", {}), mock.patch.object(kb_search, "_told", [0.0]), mock.patch.object(events, "_items", [])]:
            p.start()
            self.addCleanup(p.stop)

    def ask(self, stream=True):
        shown, end = "", None
        for ev in llm_client.ask_stream([{"role": "user", "content": "q"}], stream=stream):
            if ev[0] == "delta":
                shown += ev[1]
            elif ev[0] == "reset":
                shown = ""
            else:
                end = ev
        if stream:
            self.assertEqual(shown, end[1])           # the screen shows exactly the final answer, no piece from the failed one
        return end[1]

    def notes(self):
        return [e["text"] for e in events.since(0)[0]]

    def test_no_failure_no_notice(self):
        self.assertEqual(self.ask(), "Answer anthropic")
        self.assertEqual((len(self.server.seen), self.notes()), (1, []))

    def test_every_failure_goes_to_another_provider(self):
        for how in ("500", "hang", "cut", "drop", "empty"):
            for stream in (True, False):
                if not stream and how in ("cut", "drop"):
                    continue
                with self.subTest(how=how, stream=stream):
                    routing._down.clear(), llm_client._away.clear(), events._items.clear(), self.server.seen.clear()
                    self.server.how = {"anthropic": how}
                    self.assertEqual(self.ask(stream), "Answer google-vertex")
                    self.assertEqual(len(self.server.seen), 2)
                    self.assertEqual(self.server.seen[1]["ignore"], ["anthropic"])
                    self.assertEqual(len(self.notes()), 1)
                    self.assertIn("Anthropic did not answer, Google is answering", self.notes()[0])

    def test_failed_provider_is_skipped_then_returns(self):
        self.server.how = {"anthropic": "500"}
        self.ask()
        self.ask()
        self.assertEqual(len(self.server.seen), 3)                      # the second answer skips the failed one right away
        self.assertEqual(len(self.notes()), 1)                          # and does not repeat the notification
        self.server.how = {}
        for k in routing._down:
            routing._down[k] = 0
        self.assertEqual(self.ask(), "Answer anthropic")
        self.assertIn("is answering again", self.notes()[1])

    def test_silent_switch_by_openrouter_is_shown(self):
        self.server.how = {"anthropic": "openrouter"}
        self.ask()
        self.assertEqual(len(self.server.seen), 1)
        self.assertIn("Google is answering", self.notes()[0])

    def test_automatic_provider(self):
        self.server.how = {"anthropic": "500"}
        with mock.patch.object(config, "PROVIDER", ""):
            self.assertEqual(self.ask(), "Answer google-vertex")
        self.assertEqual(len(self.notes()), 1)

    def test_all_down_shows_first_reason(self):
        self.server.how = dict.fromkeys(NAMES, "500")
        with self.assertRaisesRegex(llm_client.LLMError, "500"):
            self.ask()
        self.assertEqual(len(self.server.seen), 2)

    def test_money_error_is_not_retried(self):
        self.server.how = {"anthropic": "402"}
        with self.assertRaisesRegex(llm_client.LLMError, "balance"):
            self.ask()
        self.assertEqual(len(self.server.seen), 1)

    def test_single_provider_is_retried(self):
        models._endpoints[self.MODEL] = (time.time(), [{"slug": "anthropic", "name": "Anthropic", "trouble": False}])
        self.server.how = {"anthropic": "500"}
        with self.assertRaises(llm_client.LLMError):
            self.ask()
        self.assertEqual([r.get("ignore") for r in self.server.seen], [None, None])
        self.assertEqual(routing.down(self.MODEL), [])

    def embed(self, texts=("q",)):
        return kb_search._embed(list(texts), {"prompt_tokens": 0, "cost": 0.0})

    def test_search_goes_to_another_provider(self):
        for how in ("500", "hang"):
            with self.subTest(how=how):
                routing._down.clear(), kb_search._took.clear(), self.server.seen.clear()
                self.server.how = {"anthropic": how}
                self.assertEqual(len(self.embed()), 1)
                self.assertEqual([r["order"] for r in self.server.seen], [["anthropic"], ["google-vertex"]])
                self.assertEqual(self.server.seen[1]["ignore"], ["anthropic"])
                self.server.seen.clear()
                self.embed()
                self.assertNotEqual(self.server.seen[0]["order"], ["anthropic"])
        self.assertEqual(len(self.notes()), 1)
        self.assertIn("Anthropic is not answering, switched to Google", self.notes()[0])

    def test_index_batch_switches(self):
        self.server.how = {"anthropic": "500"}
        with mock.patch.object(kb_search, "_get_client", lambda: llm_client._get_client().with_options(max_retries=0)):
            self.assertEqual(len(self.embed(("a", "b"))), 2)
        self.assertEqual(len(self.server.seen), 2)

    def test_search_gives_up_in_time(self):
        self.server.how = dict.fromkeys(NAMES, "hang")
        t = time.monotonic()
        with self.assertLogs("kb_search", "WARNING"), self.assertRaisesRegex(kb_search.SearchError, "did not answer within 1 s"):
            self.embed()
        self.assertLess(time.monotonic() - t, 1.4)
        self.assertEqual(len({r["order"][0] for r in self.server.seen}), 3)      # three different providers


if __name__ == "__main__":
    unittest.main()
