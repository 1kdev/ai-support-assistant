"""List of OpenRouter models and providers with prices, for choosing a model in "Settings".

The list comes from the open OpenRouter API (no key needed), is saved to data/models_cache.json
and refreshed every 10 minutes while it is in use. No internet: the last saved list is shown,
and if there has not been one yet, a short built-in one (FALLBACK).
Free models (price 0) and routers without a price of their own are left out of the list.
Providers of a model (price, request caching, availability over 5 minutes, 30 minutes and a day) are requested when the
selection window opens and refreshed while it stays open.
"""
import json
import os
import re
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor

import config
from services.i18n import tr

CACHE_FILE = config.DATA_DIR / "models_cache.json"
API = config.BASE_URL.rstrip("/")
LIST_TTL = 600                # the model list: every 10 minutes
RETRY_AFTER = 60              # OpenRouter did not answer: the next attempt no sooner than in a minute
ENDPOINTS_TTL = 600           # providers for the hints in the settings: every 10 minutes
LIVE_TTL = 45                 # providers in an open selection window: almost real time
HEALTH_TTL = 300              # availability in the model list
HEALTH_MAX = 30               # models per availability request
LOW_UPTIME = 95               # below this (in %) the provider is considered failing
NEW_DAYS = 45                 # a model is marked as new for this many days
ID_RE = re.compile(r"^[\w.\-:~]+/[\w.\-:~]+$")

_lock = threading.Lock()
_mem = None                   # {"updated": time, "models": [...], "source": "live" | "cache" | "offline"}
_failed_at = 0.0              # when the list last failed to load
_endpoints = {}               # model id -> (time, list of providers)


class ModelsError(Exception):
    pass


# If there is no internet and no saved list either: this minimum (prices as of 2026-12-23, per 1M tokens, $).
FALLBACK = [
    {"id": "anthropic/claude-haiku-5.5", "name": "Claude Haiku 5.5", "vendor": "Anthropic", "in": 0.10, "out": 0.50, "cache_read": 0.01, "cache_write": 0.125, "ctx": 1000000, "vision": True},
    {"id": "anthropic/claude-sonnet-5.6", "name": "Claude Sonnet 5.6", "vendor": "Anthropic", "in": 2.0, "out": 10.0, "cache_read": 0.10, "cache_write": 2.5, "ctx": 1000000, "vision": True},
    {"id": "qwen/qwen3.8-flash", "name": "Qwen3.8 Flash", "vendor": "Qwen", "in": 0.15, "out": 0.47, "cache_read": 0.016, "cache_write": 0.2, "ctx": 1000000, "vision": True},
    {"id": "qwen/qwen3.7-flash", "name": "Qwen3.7 Flash", "vendor": "Qwen", "in": 0.03, "out": 0.13, "cache_read": 0.006, "cache_write": 0.038, "ctx": 1000000, "vision": True},
    {"id": "deepseek/deepseek-v4.1-flash-1214", "name": "DeepSeek V4.1 Flash 1214", "vendor": "DeepSeek", "in": 0.019, "out": 0.13, "cache_read": 0.0006, "cache_write": None, "ctx": 1048576, "vision": True},
    {"id": "google/gemini-3.8-flash", "name": "Gemini 3.8 Flash", "vendor": "Google", "in": 0.825, "out": 4.125, "cache_read": 0.0825, "cache_write": 0.0417, "ctx": 1048576, "vision": True},
    {"id": "openai/gpt-6-luna", "name": "GPT-6 Luna", "vendor": "OpenAI", "in": 0.10, "out": 0.50, "cache_read": 0.01, "cache_write": 0.125, "ctx": 1050000, "vision": True},
]

# What we recommend and for what. A family is given, not a model: the newest matching model is taken from the live list,
# so when the next version comes out it appears in the recommendations by itself. No prices in the notes: they change.
# "for": main (customer answers), fast (service: language, translation), vision (screenshots), study (assistant).
RECS = [
    {"family": r"anthropic/claude-haiku-[\d.]+", "badges": ["Fast", "Cache"], "for": ["main", "study", "vision", "fast"],
     "note": "Lightweight Claude model: fast answers, request caching noticeably lowers the price."},
    {"family": r"qwen/qwen[\d.]+-flash", "badges": ["Fast"], "for": ["main", "study", "vision", "fast"],
     "note": "Lightweight Qwen model: fast chat answers."},
    {"family": r"deepseek/deepseek-v[\d.]+-flash(-\d{4})?", "badges": ["Fast"], "for": ["main", "fast", "study", "vision"],
     "note": "Lightweight DeepSeek model."},
    {"family": r"openai/gpt-[\d.]+-luna", "badges": ["Fast"], "for": ["main", "fast", "study", "vision"],
     "note": "The smallest OpenAI model of this generation."},
    {"family": r"qwen/qwen[\d.]+-plus", "badges": ["Balance"], "for": ["main", "study", "vision"],
     "note": "Mid-size Qwen model: between flash and max."},
    {"family": r"google/gemini-[\d.]+-flash", "badges": ["Balance"], "for": ["main", "vision"],
     "note": "Fast Google model, understands images."},
    {"family": r"openai/gpt-[\d.]+-terra", "badges": ["Balance"], "for": ["main", "study"],
     "note": "Mid-size OpenAI model."},
    {"family": r"anthropic/claude-sonnet-[\d.]+", "badges": ["Quality"], "for": ["main", "study"],
     "note": "Careful answers, but slower than Haiku. Turn on streaming: the text appears right away."},
    {"family": r"anthropic/claude-opus-[\d.]+", "badges": ["Maximum"], "for": ["main"],
     "note": "The top Claude model. Usually overkill for ordinary support questions."},
    {"family": r"google/gemini-[\d.]+-flash-lite", "badges": ["Fast"], "for": ["fast", "vision"],
     "note": "Ultra-light Google model, understands images."},
    {"family": r"qwen/qwen3\.7-flash", "badges": ["Fast"], "for": ["fast", "vision", "study"],
     "note": "The previous Qwen flash: tested on language detection, translation and screenshots."},
]
CHEAP = 1.0                   # input + output per 1M tokens up to this price: the "Cheap" badge


def _per_million(value):
    """Price per token (a string from the API) -> dollars per 1M tokens."""
    try:
        return round(float(value) * 1_000_000, 4)
    except (TypeError, ValueError):
        return None


def _get(url, timeout=15, key=""):
    headers = {"Accept": "application/json", "User-Agent": "support-helper"}
    if key:
        headers["Authorization"] = "Bearer " + key
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise ModelsError(tr("OpenRouter returned error {code}", code=e.code))
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise ModelsError(tr("Cannot reach OpenRouter: {err}", err=e))


def _priced(m):
    """A model with a real price. Zero: free ones, a negative price: routers (openrouter/auto and the like)."""
    a, b = m.get("in"), m.get("out")
    return a is not None and b is not None and a >= 0 and b >= 0 and a + b > 0


def _tier(pricing):
    """Higher price for long requests: {"from": from how many tokens, "in", "out"} or None. The first threshold is used."""
    rows = [o for o in pricing.get("overrides") or [] if isinstance(o, dict) and o.get("min_prompt_tokens") and o.get("prompt") is not None]
    if not rows:
        return None
    o = min(rows, key=lambda r: r["min_prompt_tokens"])
    return {"from": o["min_prompt_tokens"], "in": _per_million(o.get("prompt")), "out": _per_million(o.get("completion"))}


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
    row = {
        "id": mid, "name": short or full, "vendor": vendor if short else mid.split("/")[0],
        "in": _per_million(pricing.get("prompt")), "out": _per_million(pricing.get("completion")),
        "cache_read": _per_million(pricing.get("input_cache_read")),
        "cache_write": _per_million(pricing.get("input_cache_write")),
        "ctx": m.get("context_length"), "vision": "image" in (arch.get("input_modalities") or []),
        "created": m.get("created") or 0, "tier": _tier(pricing),
    }
    return row if _priced(row) and not mid.endswith(":free") else None


def _read_file():
    try:
        with open(CACHE_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if isinstance(data.get("models"), list):
            data["models"] = [m for m in data["models"] if _priced(m)]      # the file may come from an older version, with free models
            return data if data["models"] else None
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
    global _mem, _failed_at
    with _lock:
        mem = _mem or _read_file()
        now = time.time()
        fresh = bool(mem) and (now - mem.get("updated", 0) < LIST_TTL or now - _failed_at < RETRY_AFTER)
        if force or not fresh:
            try:
                rows = [t for t in (_trim(m) for m in _get(API + "/models")["data"]) if t]
                if not rows:
                    raise ModelsError("empty list")
                mem = {"updated": time.time(), "models": rows, "source": "live"}
                _write_file(mem)
                _failed_at = 0.0
            except (ModelsError, KeyError, TypeError, AttributeError):
                _failed_at = now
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
    """Recommendations per task: {task: [{id, name, badges, note, prices...}]}. The newest model of each family is taken.

    ``badges`` and ``note`` are translated for the current request; ``badge_keys`` keeps the English badge names."""
    out, seen = {}, set()
    for rec in RECS:
        pattern = re.compile(rec["family"])
        found = [m for m in models if pattern.fullmatch(m["id"])]
        if not found:
            continue
        m = max(found, key=lambda x: x.get("created") or 0)
        if m["id"] in seen:
            continue
        seen.add(m["id"])
        badges = rec["badges"] + (["Cheap"] if (m.get("in") or 0) + (m.get("out") or 0) <= CHEAP else [])
        for purpose in rec["for"]:
            if purpose == "vision" and not m.get("vision"):
                continue
            out.setdefault(purpose, []).append({**m, "badges": [tr(b) for b in badges], "badge_keys": list(badges), "note": tr(rec["note"])})
    if "fast" in out:                                   # price matters for service tasks: cheap ones first
        out["fast"].sort(key=lambda m: (m.get("in") or 0) + (m.get("out") or 0))
    return out


def overview(force=False):
    mem = load(force)
    return {"models": mem["models"], "recs": recommended(mem["models"]), "updated": mem.get("updated", 0), "source": mem.get("source", "cache"),
            "new_since": time.time() - NEW_DAYS * 86400}


def _fetch_endpoints(model_id):
    """OpenRouter gives speed and latency only to requests with a key, the rest is public. The key was refused: the public data is used."""
    url = f"{API}/models/{model_id}/endpoints"
    if config.API_KEY:
        try:
            return _get(url, key=config.API_KEY)
        except ModelsError:
            pass
    return _get(url)


def _low(a, b):
    """The worse of two values, if there is data."""
    return min((x for x in (a, b) if x is not None), default=None)


def provider_status(model_id, max_age=LIVE_TTL):
    """{"providers": [...], "updated": time, "stale": True if OpenRouter did not answer and older data is shown}.
    Identical providers (regions) are merged into one row: the price of the cheapest, the availability of the worst."""
    if not ID_RE.match(model_id or ""):
        raise ModelsError(tr("Invalid model name."))
    now = time.time()
    with _lock:
        hit = _endpoints.get(model_id)
    if hit and now - hit[0] < max_age:
        return {"providers": hit[1], "updated": hit[0], "stale": False}
    try:
        data = _fetch_endpoints(model_id)
    except ModelsError:
        if hit:
            return {"providers": hit[1], "updated": hit[0], "stale": True}
        raise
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
            "tier": _tier(price),
            "ctx": e.get("context_length"), "max_out": e.get("max_completion_tokens"),
            "quant": (e.get("quantization") or "") if e.get("quantization") != "unknown" else "",
            "uptime_5m": e.get("uptime_last_5m"), "uptime": e.get("uptime_last_30m"), "uptime_1d": e.get("uptime_last_1d"),
            "status": e.get("status") or 0,
            "speed": _speed(e.get("throughput_last_30m")), "latency": _speed(e.get("latency_last_30m")),
            "implicit_cache": bool(e.get("supports_implicit_caching")),
            "explicit_cache": price.get("input_cache_write") is not None,
            "regions": 1,
        }
        old = rows.get(slug)
        if old:
            cheap = row if (row["in"] or 0) + (row["out"] or 0) < (old["in"] or 0) + (old["out"] or 0) else old
            rows[slug] = {**cheap, "regions": old["regions"] + 1, "status": min(old["status"], row["status"]),
                          "implicit_cache": old["implicit_cache"] or row["implicit_cache"],
                          "explicit_cache": old["explicit_cache"] or row["explicit_cache"],
                          **{k: _low(old[k], row[k]) for k in ("uptime_5m", "uptime", "uptime_1d")}}
        else:
            rows[slug] = row
    for r in rows.values():
        recent = _low(r["uptime_5m"], r["uptime"])
        r["trouble"] = r["status"] < 0 or (recent is not None and recent < LOW_UPTIME)
    result = sorted(rows.values(), key=lambda r: ((r["in"] or 0) + (r["out"] or 0), r["name"]))
    with _lock:
        _endpoints[model_id] = (now, result)
    return {"providers": result, "updated": now, "stale": False}


def providers(model_id):
    """Model providers for the hints in the settings (the data may be older than in an open window)."""
    return provider_status(model_id, ENDPOINTS_TTL)["providers"]


def cached_providers(model_id):
    """(time, providers) from memory, without a network request, or None."""
    with _lock:
        return _endpoints.get(model_id)


def health(ids):
    """Availability for the model list: {id: {"uptime": of the best provider over 30 minutes, "total", "trouble", "updated"}}.
    OpenRouter moves to a working provider by itself, so the best one matters for a model. No answer: the model is left out."""
    ids = [i for i in dict.fromkeys(ids) if ID_RE.match(i)][:HEALTH_MAX]

    def one(mid):
        try:
            return mid, provider_status(mid, HEALTH_TTL)
        except ModelsError:
            return mid, None
    out = {}
    if ids:
        with ThreadPoolExecutor(max_workers=8) as pool:
            for mid, st in pool.map(one, ids):
                if st is None:
                    continue
                rows = st["providers"]
                up = [r["uptime"] for r in rows if r["uptime"] is not None]
                out[mid] = {"uptime": max(up) if up else None, "total": len(rows), "trouble": sum(r["trouble"] for r in rows), "updated": st["updated"]}
    return out


def _speed(value):
    """Median speed (tokens per second) or latency (ms), if OpenRouter provides them."""
    if isinstance(value, dict):
        value = value.get("p50")
    try:
        return round(float(value)) if value else None
    except (TypeError, ValueError):
        return None
