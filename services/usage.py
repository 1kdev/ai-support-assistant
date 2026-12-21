"""Accounting of spent tokens and money. Stored in usage.json and survives restarts."""
import json
import os
import threading

import config

_lock = threading.Lock()

_EMPTY = {
    "requests": 0,
    "prompt_tokens": 0,      # input tokens (including those that hit the prompt cache)
    "cached_tokens": 0,      # of which read from the prompt cache
    "completion_tokens": 0,  # output tokens
    "cost_usd": 0.0,         # how much OpenRouter charged, $
}


def load():
    if not config.USAGE_FILE.exists():
        return dict(_EMPTY)
    with open(config.USAGE_FILE, encoding="utf-8") as f:
        return {**_EMPTY, **json.load(f)}


def add(prompt_tokens, completion_tokens, cached_tokens, cost):
    """Adds the spending of one request and returns the summary. cost is in dollars."""
    with _lock:
        data = load()
        data["requests"] += 1
        data["prompt_tokens"] += prompt_tokens
        data["cached_tokens"] += cached_tokens
        data["completion_tokens"] += completion_tokens
        data["cost_usd"] += cost
        tmp = str(config.USAGE_FILE) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2)
        os.replace(tmp, config.USAGE_FILE)
    return summary()


def summary():
    """Data for the UI: totals and progress of the current million."""
    data = load()
    total = data["prompt_tokens"] + data["completion_tokens"]
    data["total_tokens"] = total
    data["millions_done"] = total // 1_000_000        # how many millions have already been spent
    data["current_million"] = total % 1_000_000       # progress bar, resets at every million
    data["limit"] = config.TOKEN_LIMIT
    data["limit_reached"] = bool(config.TOKEN_LIMIT) and total >= config.TOKEN_LIMIT
    return data


def reset():
    """Resets the counter (button in the settings)."""
    with _lock:
        if config.USAGE_FILE.exists():
            config.USAGE_FILE.unlink()
    return summary()
