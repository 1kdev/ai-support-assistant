"""List of OpenRouter models and providers with prices, for choosing a model in "Settings".

The list comes from the open OpenRouter API (no key needed), is saved to data/models_cache.json
and refreshed once a day. No internet: the last saved list is shown,
and if there has not been one yet, a short built-in one (FALLBACK).
Providers of a specific model (who is cheaper, who has request caching) are requested when the selection window opens.
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request

import config
from services.i18n import tr

CACHE_FILE = config.DATA_DIR / "models_cache.json"
API = config.BASE_URL.rstrip("/")
LIST_TTL = 24 * 3600          # the model list is refreshed once a day
ENDPOINTS_TTL = 600           # model providers: every 10 minutes
ID_RE = re.compile(r"^[\w.\-:~]+/[\w.\-:~]+$")

_lock = threading.Lock()
_mem = None                   # {"updated": time, "models": [...], "source": "live" | "cache" | "offline"}
_endpoints = {}               # model id -> (time, list of providers)


class ModelsError(Exception):
    pass


# If there is no internet and no saved list either: this minimum (prices as of 2026-11-17, per 1M tokens, $).
FALLBACK = [
    {"id": "qwen/qwen3.8-flash", "name": "Qwen3.8 Flash", "vendor": "Qwen", "in": 0.15, "out": 0.47, "cache_read": 0.016, "cache_write": None, "ctx": 1000000, "vision": True},
    {"id": "qwen/qwen3.7-flash", "name": "Qwen3.7 Flash", "vendor": "Qwen", "in": 0.03, "out": 0.13, "cache_read": 0.006, "cache_write": 0.038, "ctx": 1000000, "vision": True},
    {"id": "anthropic/claude-haiku-5.5", "name": "Claude Haiku 5.5", "vendor": "Anthropic", "in": 0.10, "out": 0.50, "cache_read": 0.01, "cache_write": 0.125, "ctx": 1000000, "vision": True},
    {"id": "anthropic/claude-sonnet-5.5", "name": "Claude Sonnet 5.5", "vendor": "Anthropic", "in": 2.0, "out": 10.0, "cache_read": 0.10, "cache_write": 2.5, "ctx": 1000000, "vision": True},
    {"id": "deepseek/deepseek-v4-flash", "name": "DeepSeek V4 Flash", "vendor": "DeepSeek", "in": 0.09, "out": 0.18, "cache_read": 0.018, "cache_write": None, "ctx": 1048576, "vision": False},
    {"id": "google/gemini-3.5-flash", "name": "Gemini 3.5 Flash", "vendor": "Google", "in": 1.5, "out": 9.0, "cache_read": 0.15, "cache_write": None, "ctx": 1048576, "vision": True},
    {"id": "openai/gpt-5.4-mini", "name": "GPT-5.4 Mini", "vendor": "OpenAI", "in": 0.75, "out": 4.5, "cache_read": 0.075, "cache_write": None, "ctx": 400000, "vision": True},
]

# What we recommend and for what. "for": main (customer answers), fast (service: language, translation),
# vision (screenshots), study (assistant). Models that OpenRouter does not currently have drop out of the recommendations by themselves.
RECS = [
    {"id": "qwen/qwen3.8-flash", "badges": ["Fast", "Cheap"], "for": ["main", "study", "vision"],
     "note": "Lightweight Qwen model: a good chat answer in a few seconds at a very low price."},
    {"id": "anthropic/claude-haiku-5.5", "badges": ["Fast", "Cheap", "Cache"], "for": ["main", "study", "vision", "fast"],
     "note": "Lightweight Claude model: priced like Qwen, usually faster than Sonnet. Request caching gives up to a 90% discount."},
    {"id": "deepseek/deepseek-v4-flash", "badges": ["Cheap"], "for": ["main", "fast", "study"],
     "note": "One of the cheapest. Reads text only: screenshots are not sent to it."},
    {"id": "qwen/qwen3.7-plus", "badges": ["Balance"], "for": ["main", "study", "vision"],
     "note": "Larger Qwen model: more careful on hard questions, twice the price of flash."},
    {"id": "google/gemini-3.5-flash", "badges": ["Balance"], "for": ["main", "vision"],
     "note": "Fast Google model with a good understanding of many languages."},
    {"id": "openai/gpt-5.4-mini", "badges": ["Balance"], "for": ["main", "study"],
     "note": "Compact OpenAI model: steady answers, request caching turns on by itself."},
    {"id": "anthropic/claude-sonnet-5.5", "badges": ["Quality"], "for": ["main", "study"],
     "note": "The most careful answers, but noticeably slower (about 20 s). Turn on streaming: the text appears right away."},
    {"id": "anthropic/claude-opus-5.5", "badges": ["Maximum"], "for": ["main"],
     "note": "The strongest and most expensive. Overkill for ordinary support questions."},
    {"id": "qwen/qwen3.7-flash", "badges": ["Fast", "Cheap"], "for": ["fast", "vision", "study"],
     "note": "The cheapest of the tested ones: good for language detection and translation."},
    {"id": "google/gemini-3.5-flash-lite", "badges": ["Fast", "Cheap"], "for": ["fast", "vision"],
     "note": "Ultra-light Google model, understands images."},
    {"id": "openai/gpt-5.4-nano", "badges": ["Fast", "Cheap"], "for": ["fast"],
     "note": "Smallest OpenAI model: for short service tasks."},
]


def _per_million(value):
    """Price per token (a string from the API) -> dollars per 1M tokens."""
    try:
        return round(float(value) * 1_000_000, 4)
    except (TypeError, ValueError):
        return None


def _get(url, timeout=15):
    req = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "support-helper"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise ModelsError(tr("OpenRouter returned error {code}", code=e.code))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ModelsError(tr("Cannot reach OpenRouter: {err}", err=e))


def _trim(m):
    """Keeps only what is needed from the API answer: a compact dict with prices per 1M tokens."""
    arch = m.get("architecture") or {}
    outs = arch.get("output_modalities") or []
    mid = m.get("id") or ""
    # text models only: no image or audio generators, no batch (:batch) or "floating" (~...) variants
    if not mid or mid.startswith("~") or mid.endswith(":batch") or "text" not in outs or any(o != "text" for o in outs):
        return None
    pricing = m.get("pricing") or {}
    full = m.get("name") or mid
    vendor, _, short = full.partition(": ")
    return {
        "id": mid, "name": short or full, "vendor": vendor if short else mid.split("/")[0],
        "in": _per_million(pricing.get("prompt")), "out": _per_million(pricing.get("completion")),
        "cache_read": _per_million(pricing.get("input_cache_read")),
        "cache_write": _per_million(pricing.get("input_cache_write")),
        "ctx": m.get("context_length"), "vision": "image" in (arch.get("input_modalities") or []),
        "created": m.get("created") or 0,
    }


def _read_file():
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data.get("models"), list):
            return data
    except (OSError, ValueError, AttributeError):
        pass
    return None


def _write_file(data):
    try:
        tmp = str(CACHE_FILE) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, CACHE_FILE)
    except OSError:
        pass            # the list cache is optional


def load(force=False):
    """Model list: {"models": [...], "updated": time, "source": "live" | "cache" | "offline"}."""
    global _mem
    with _lock:
        mem = _mem or _read_file()
        fresh = bool(mem) and time.time() - mem.get("updated", 0) < LIST_TTL
        if force or not fresh:
            try:
                rows = [t for t in (_trim(m) for m in _get(API + "/models")["data"]) if t]
                if not rows:
                    raise ModelsError("empty list")
                mem = {"updated": time.time(), "models": rows, "source": "live"}
                _write_file(mem)
            except (ModelsError, KeyError, TypeError):
                if not mem:
                    mem = {"updated": 0, "models": FALLBACK, "source": "offline"}
                else:
                    mem = {**mem, "source": "cache"}
        _mem = mem
        return mem


def known(model_id):
    """A model from the already loaded list (no network requests) or None."""
    mem = _mem or _read_file()
    return next((m for m in (mem or {}).get("models", []) if m["id"] == model_id), None)


def recommended(models):
    """Recommendations per task: {task: [{id, name, badges, note, prices...}]}. A model missing at OpenRouter is skipped.

    ``badges`` and ``note`` are translated for the current request; ``badge_keys`` keeps the English badge names."""
    by_id = {m["id"]: m for m in models}
    out = {}
    for rec in RECS:
        m = by_id.get(rec["id"])
        if not m:
            continue
        for purpose in rec["for"]:
            if purpose == "vision" and not m.get("vision"):
                continue
            out.setdefault(purpose, []).append({**m, "badges": [tr(b) for b in rec["badges"]], "badge_keys": list(rec["badges"]), "note": tr(rec["note"])})
    if "fast" in out:                                   # price matters for service tasks: cheap ones first
        out["fast"].sort(key=lambda m: (m.get("in") or 0) + (m.get("out") or 0))
    return out


def overview(force=False):
    mem = load(force)
    return {"models": mem["models"], "recs": recommended(mem["models"]), "updated": mem.get("updated", 0), "source": mem["source"]}


def providers(model_id):
    """Model providers: each with price, request caching and availability. Identical providers (regions) are merged into one row."""
    if not ID_RE.match(model_id or ""):
        raise ModelsError(tr("Invalid model name."))
    now = time.time()
    with _lock:
        hit = _endpoints.get(model_id)
        if hit and now - hit[0] < ENDPOINTS_TTL:
            return hit[1]
    data = _get(f"{API}/models/{model_id}/endpoints")
    rows = {}
    for e in (data.get("data") or {}).get("endpoints") or []:
        price = e.get("pricing") or {}
        slug = ((e.get("tag") or e.get("provider_name") or "").split("/")[0]).lower()
        if not slug:
            continue
        row = {
            "slug": slug, "name": e.get("provider_name") or slug,
            "in": _per_million(price.get("prompt")), "out": _per_million(price.get("completion")),
            "cache_read": _per_million(price.get("input_cache_read")),
            "cache_write": _per_million(price.get("input_cache_write")),
            "ctx": e.get("context_length"), "max_out": e.get("max_completion_tokens"),
            "quant": (e.get("quantization") or "") if e.get("quantization") != "unknown" else "",
            "uptime": e.get("uptime_last_30m"),
            "speed": _speed(e.get("throughput_last_30m")),
            "implicit_cache": bool(e.get("supports_implicit_caching")),
            "explicit_cache": price.get("input_cache_write") is not None,
            "regions": 1,
        }
        old = rows.get(slug)
        if old:
            old["regions"] += 1
            old["implicit_cache"] = old["implicit_cache"] or row["implicit_cache"]
            old["explicit_cache"] = old["explicit_cache"] or row["explicit_cache"]
            if (row["in"] or 0) + (row["out"] or 0) < (old["in"] or 0) + (old["out"] or 0):
                row.update(regions=old["regions"], implicit_cache=old["implicit_cache"], explicit_cache=old["explicit_cache"])
                rows[slug] = row
        else:
            rows[slug] = row
    result = sorted(rows.values(), key=lambda r: ((r["in"] or 0) + (r["out"] or 0), r["name"]))
    with _lock:
        _endpoints[model_id] = (now, result)
    return result


def _speed(value):
    """Generation speed, tokens per second (if OpenRouter provides it)."""
    if isinstance(value, dict):
        value = value.get("p50")
    try:
        return round(float(value)) if value else None
    except (TypeError, ValueError):
        return None
