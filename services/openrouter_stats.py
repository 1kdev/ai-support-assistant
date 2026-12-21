"""Spending statistics straight from OpenRouter (not from local files).

- key_info(): GET /key, works with a regular key. Spending of the key today, this week, this month and in total,
  limit and remainder. Counts everything that went through this key, including other programs.
- activity(): GET /activity, needs a management key. Spending per day over the last 30 days.
"""
import json
import urllib.error
import urllib.request
from datetime import datetime, timezone

import config
from services.i18n import tr

class ORError(Exception):
    pass


def _get(path, key):
    if not key:
        raise ORError(tr("The key is not set."))
    req = urllib.request.Request(
        config.BASE_URL.rstrip("/") + path,
        headers={"Authorization": "Bearer " + key, "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=config.REQUEST_TIMEOUT) as r:
            return json.loads(r.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 401:
            raise ORError(tr("OpenRouter did not accept the key (401). Check the key in Settings."))
        if e.code == 403:
            raise ORError(tr("These data need an OpenRouter management key (403)."))
        raise ORError(tr("OpenRouter returned error {code}.", code=e.code))
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        raise ORError(tr("Cannot reach OpenRouter: {err}", err=e))


def key_info():
    d = _get("/key", config.API_KEY).get("data") or {}
    return {
        "label": d.get("label"),
        "usage": d.get("usage", 0),
        "usage_daily": d.get("usage_daily", 0),
        "usage_weekly": d.get("usage_weekly", 0),
        "usage_monthly": d.get("usage_monthly", 0),
        "limit": d.get("limit"),
        "limit_remaining": d.get("limit_remaining"),
        "is_free_tier": d.get("is_free_tier", False),
    }

def activity():
    if not config.MANAGEMENT_KEY:
        raise ORError(tr("The OpenRouter chart needs a management key: add it under Settings -> Model."))
    rows = _get("/activity", config.MANAGEMENT_KEY).get("data") or []
    days = {}
    for r in rows:
        day = days.setdefault(r.get("date", "")[:10], {"date": r.get("date", "")[:10], "cost": 0.0, "requests": 0, "tokens": 0})
        day["cost"] += float(r.get("usage") or 0)
        day["requests"] += int(r.get("requests") or 0)
        day["tokens"] += int(r.get("prompt_tokens") or 0) + int(r.get("completion_tokens") or 0) + int(r.get("reasoning_tokens") or 0)
    result = sorted((d for d in days.values() if d["date"]), key=lambda d: d["date"])

    # /activity does not return the current day (UTC): we add it from /key
    today = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    if not any(d["date"] == today for d in result):
        try:
            spent = float(key_info().get("usage_daily") or 0)
            if spent:
                result.append({"date": today, "cost": spent, "requests": 0, "tokens": 0})
        except ORError:
            pass
    return result