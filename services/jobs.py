"""Background jobs while the site runs: the daily backup and the balance check.
Started once from app.py. Reports results through services.events (notifications in the page corner)."""
import threading
import time

import config
from services import backup, balance, events

_started = False
_state = {"low_notified": 0.0, "token_notified": 0.0}


def tick():
    """One pass: backup first, then balance. Errors must not kill the thread."""
    try:
        made = backup.auto_if_needed()
        if made:
            events.push("Backup made: {files} files, {kb} KB", {"settings": "backup"}, "ok", files=made["files"], kb=made["size"] // 1024)
    except Exception:
        pass
    try:
        from support import prompt_builder
        prompt_builder.warm_index()                  # vectors for new articles and answers are computed ahead of time, not during the first question
    except Exception:
        pass
    try:
        from services import updater
        updater.notify_if_new()                      # a new version appeared in the repository: one notification
    except Exception:
        pass
    try:
        from auth import store as auth_store
        auth_store.cleanup()               # expired sessions and invitations, old login log rows
    except Exception:
        pass
    try:
        from support import stale
        stale.scan()                       # if the knowledge base changed, finds saved answers that may have become outdated
    except Exception:
        pass
    try:
        info = balance.status(force=True)
        now = time.time()
        if info["low"] and now - _state["low_notified"] > 6 * 3600:      # at most once every 6 hours
            _state["low_notified"] = now
            events.push("Low OpenRouter balance: ${left} left ({source})", {"settings": "connect"}, "warn", left=f"{info['remaining']:.2f}", source=info["source"])
        if info["token_limit_low"] and now - _state["token_notified"] > 6 * 3600:
            _state["token_notified"] = now
            events.push("The token limit from the settings is almost used up", {"settings": "cache"}, "warn")
    except Exception:
        pass


def _loop():
    try:
        from support import stats_log
        stats_log.sync()                             # entries from the window history go into the permanent log used for reports
    except Exception:
        pass
    time.sleep(5)
    try:
        from support import prompt_builder
        prompt_builder.warm_index()                  # right after start-up, so the first question does not wait for the search index rebuild
    except Exception:
        pass
    time.sleep(15)                                   # let the site finish starting
    while True:
        tick()
        time.sleep(15 * 60)


def start():
    global _started
    if _started:
        return
    _started = True
    from support import cache
    threading.Thread(target=cache.assign_projects, name="cache-projects", daemon=True).start()
    threading.Thread(target=_loop, name="jobs", daemon=True).start()
