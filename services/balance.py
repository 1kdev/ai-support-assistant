"""Предупреждение о конце денег на OpenRouter.

Остаток берётся из лимита ключа (если на ключе стоит лимит) или, при management-ключе, из баланса аккаунта.
Если OpenRouter остаток не показывает, предупреждать не о чем: интерфейс просто пишет, что остаток неизвестен.
Порог задаётся в «Настройки → Кэш и лимит» (config.BALANCE_WARN_USD). Результат запоминается на 5 минут.
"""
import time

import config
from services import openrouter_stats, usage

_cache = {"t": 0, "data": None}
TTL = 300


def _credits():
    d = openrouter_stats._get("/credits", config.MANAGEMENT_KEY).get("data") or {}
    return float(d.get("total_credits") or 0) - float(d.get("total_usage") or 0)


def status(force=False):
    if not force and _cache["data"] and time.time() - _cache["t"] < TTL:
        return _cache["data"]
    warn = float(getattr(config, "BALANCE_WARN_USD", 1.0) or 0)
    out = {"remaining": None, "source": "", "warn_at": warn, "low": False, "error": "", "daily": None, "token_limit_low": False}
    total = usage.summary()
    if total.get("limit") and total["total_tokens"] >= 0.9 * total["limit"]:
        out["token_limit_low"] = True                       # локальный лимит токенов почти исчерпан
    if config.API_KEY:
        try:
            info = openrouter_stats.key_info()
            out["daily"] = info.get("usage_daily")
            if info.get("limit_remaining") is not None:
                out.update(remaining=float(info["limit_remaining"]), source="лимит ключа")
        except openrouter_stats.ORError as e:
            out["error"] = str(e)
        if out["remaining"] is None and config.MANAGEMENT_KEY:
            try:
                out.update(remaining=_credits(), source="баланс аккаунта")
            except openrouter_stats.ORError as e:
                out["error"] = out["error"] or str(e)
    out["low"] = bool(warn and out["remaining"] is not None and out["remaining"] < warn)
    _cache.update(t=time.time(), data=out)
    return out
