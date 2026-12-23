"""Model list: no free models, recommendations from the live list, provider availability."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from services import models


def raw(mid, prompt, completion, created=0, **pricing):
    return {"id": mid, "name": "V: " + mid.split("/")[1], "created": created, "context_length": 1000,
            "architecture": {"input_modalities": ["text", "image"], "output_modalities": ["text"]},
            "pricing": {"prompt": prompt, "completion": completion, **pricing}}


def endpoint(tag, m5, m30, d1, price="0.000001", status=0):
    return {"tag": tag, "provider_name": tag.split("/")[0].title(), "pricing": {"prompt": price, "completion": price}, "status": status,
            "uptime_last_5m": m5, "uptime_last_30m": m30, "uptime_last_1d": d1}


class Base(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.file = Path(tmp.name) / "models.json"
        for p in (mock.patch.object(models, "CACHE_FILE", self.file), mock.patch.object(models, "_mem", None),
                  mock.patch.object(models, "_failed_at", 0.0), mock.patch.object(models, "_endpoints", {}),
                  mock.patch.object(models.config, "API_KEY", "")):
            p.start()
            self.addCleanup(p.stop)


class List(Base):
    def test_free_and_routers_are_dropped(self):
        rows = [raw("a/paid", "0.000001", "0.000002"), raw("a/zero", "0", "0"), raw("a/x:free", "0", "0"), raw("openrouter/auto", "-1", "-1"),
                raw("a/half", "0", "0.000001")]
        with mock.patch.object(models, "_get", return_value={"data": rows}):
            self.assertEqual([m["id"] for m in models.load()["models"]], ["a/paid", "a/half"])

    def test_old_file_is_cleaned(self):
        self.file.write_text(json.dumps({"updated": 1, "models": [{"id": "a/zero", "in": 0, "out": 0}, {"id": "a/paid", "in": 1, "out": 1}]}))
        with mock.patch.object(models, "_get", side_effect=models.ModelsError("no network")) as get:
            data = models.overview()
            self.assertEqual([m["id"] for m in data["models"]], ["a/paid"])
            self.assertEqual(data["source"], "cache")
            models.overview()
            self.assertEqual(get.call_count, 1)                  # right after a failure the network is left alone

    def test_newest_in_family_is_recommended(self):
        rows = [raw("anthropic/claude-sonnet-5.5", "1e-6", "1e-6", 10), raw("anthropic/claude-sonnet-5.6", "1e-6", "1e-6", 20),
                raw("anthropic/claude-sonnet-5.6-legal", "1e-6", "1e-6", 30)]
        with mock.patch.object(models, "_get", return_value={"data": rows}):
            self.assertEqual([m["id"] for m in models.overview()["recs"]["main"]], ["anthropic/claude-sonnet-5.6"])

    def test_long_request_price(self):
        m = models._trim(raw("a/b", "1e-7", "5e-7", overrides=[{"min_prompt_tokens": 100000, "prompt": "5e-7", "completion": "2.5e-6"}]))
        self.assertEqual(m["tier"], {"from": 100000, "in": 0.5, "out": 2.5})


class Providers(Base):
    def test_uptime_is_not_rounded_and_trouble_is_marked(self):
        data = {"data": {"endpoints": [endpoint("azure/eu", 100, 100, 99.861), endpoint("nebius", 100, 40, 95.2), endpoint("x", None, None, None),
                                       endpoint("down", 100, 100, 100, status=-5)]}}
        with mock.patch.object(models, "_get", return_value=data):
            rows = {r["slug"]: r for r in models.provider_status("a/b")["providers"]}
            self.assertEqual(models.health(["a/b", "junk"])["a/b"]["trouble"], 2)
        self.assertEqual(rows["azure"]["uptime_1d"], 99.861)
        self.assertEqual({k for k, r in rows.items() if r["trouble"]}, {"nebius", "down"})

    def test_regions_show_the_worst(self):
        data = {"data": {"endpoints": [endpoint("g/eu", 100, 100, 100), endpoint("g/us", 50, 90, 99)]}}
        with mock.patch.object(models, "_get", return_value=data):
            row, = models.provider_status("a/b")["providers"]
        self.assertEqual((row["regions"], row["uptime_5m"], row["trouble"]), (2, 50, True))

    def test_stale_data_is_marked(self):
        with mock.patch.object(models, "_get", return_value={"data": {"endpoints": [endpoint("g", 100, 100, 100)]}}):
            models.provider_status("a/b")
        with mock.patch.object(models, "_get", side_effect=models.ModelsError("no network")):
            self.assertTrue(models.provider_status("a/b", max_age=0)["stale"])
            with self.assertRaises(models.ModelsError):
                models.provider_status("a/other")
            self.assertEqual(models.health(["a/other"]), {})

    def test_bad_key_falls_back_to_public_data(self):
        def get(url, timeout=15, key=""):
            if key:
                raise models.ModelsError("401")
            return {"data": {"endpoints": [endpoint("g", 100, 100, 100)]}}
        with mock.patch.object(models.config, "API_KEY", "test"), mock.patch.object(models, "_get", side_effect=get):
            self.assertEqual(len(models.provider_status("a/b")["providers"]), 1)


if __name__ == "__main__":
    unittest.main()
