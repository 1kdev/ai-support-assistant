"""Warning that the OpenRouter money is running out.

The remainder comes from the key limit (if the key has one) or, with a management key, from the account balance.
If OpenRouter does not show a remainder there is nothing to warn about: the UI simply says the remainder is unknown.
The threshold is set under "Settings -> Cache and limit" (config.BALANCE_WARN_USD). The result is cached for 5 minutes.
"""
import time

import config
from services import openrouter_stats, usage
from services.i18n import tr

_cache = {"t": 0, "data": None}
TTL = 300


def _credits():
    d = openrouter_stats._get("/credits", config.MANAGEMENT_KEY).get("data") or {}
    return float(d.get("total_credits") or 0) - float(d.get("total_usage") or 0)


def status(force=False):
    """Balance status; ``source`` is translated for the current request (the cache keeps the English text)."""
    out = dict(_status(force))
    if out.get("source"):
        out["source"] = tr(out["source"])
    return out


def _status(force=False):
    if not force and _cache["data"] and time.time() - _cache["t"] < TTL:
        return _cache["data"]
    warn = float(getattr(config, "BALANCE_WARN_USD", 1.0) or 0)
    out = {"remaining": None, "source": "", "warn_at": warn, "low": False, "error": "", "daily": None, "token_limit_low": False}
    total = usage.summary()
    if total.get("limit") and total["total_tokens"] >= 0.9 * total["limit"]:
        out["token_limit_low"] = True                       # the local token limit is almost used up
    if config.API_KEY:
        try:
            info = openrouter_stats.key_info()
            out["daily"] = info.get("usage_daily")
            if info.get("limit_remaining") is not None:
                out.update(remaining=float(info["limit_remaining"]), source="key limit")
        except openrouter_stats.ORError as e:
            out["error"] = str(e)
        if out["remaining"] is None and config.MANAGEMENT_KEY:
            try:
                out.update(remaining=_credits(), source="account balance")
            except openrouter_stats.ORError as e:
                out["error"] = out["error"] or str(e)
    out["low"] = bool(warn and out["remaining"] is not None and out["remaining"] < warn)
    _cache.update(t=time.time(), data=out)
    return out
