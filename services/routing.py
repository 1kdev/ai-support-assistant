"""Which OpenRouter provider is failing right now and who to ask instead.

Asking the same provider again helps with a random delay, but not when the provider itself is down. So a provider that
returned an error or did not answer in time is left out of the requests to this model for COOLDOWN seconds, then tried again.
Shared by the main model (llm_client) and the knowledge-base search (kb_search). Nothing here waits for the network:
the provider list is taken from memory and refreshed in the background when needed."""
import threading
import time

import config
from services import models

COOLDOWN = 300            # seconds; the request cache lives about as long, so coming back earlier would not save it anyway
REFRESH = 600             # a provider list older than this is reloaded in the background

_lock = threading.Lock()
_down = {}                # (model, provider) -> do not use it until this time
_refreshing = set()


def rows(model):
    """Providers of the model from memory: [{"slug", "name", "trouble", ...}]. Empty if not loaded yet (loading starts in the background)."""
    hit = models.cached_providers(model)
    if not hit or time.time() - hit[0] > REFRESH:
        _refresh(model)
    return hit[1] if hit else []


def _refresh(model):
    if not config.API_KEY:
        return
    with _lock:
        if model in _refreshing:
            return
        _refreshing.add(model)

    def run():
        try:
            models.provider_status(model)
        except Exception:
            pass                                   # everything works without the list, OpenRouter just chooses by itself
        finally:
            with _lock:
                _refreshing.discard(model)
    threading.Thread(target=run, daemon=True).start()


def slug(model, name):
    """Name from an answer ("Google") -> the id used in requests ("google-vertex")."""
    name = (name or "").strip()
    found = next((r["slug"] for r in rows(model) if name.lower() in (r["name"].lower(), r["slug"])), None) if name else None
    return found or name.lower().replace(" ", "-")


def title(model, code):
    """Provider id -> a name for people."""
    return next((r["name"] for r in rows(model) if r["slug"] == code), code)


def down(model):
    """Providers of this model that are not used at the moment."""
    now = time.time()
    with _lock:
        for key in [k for k, until in _down.items() if until <= now]:
            del _down[key]
        return [s for m, s in _down if m == model]


def has_other(model, avoid):
    """Is there anyone else to ask. The list is unknown: we assume there is."""
    known = rows(model)
    return not known or any(r["slug"] not in avoid for r in known)


def mark_down(model, code):
    """The provider is failing. The only one left is never excluded: nobody would be left to answer. Returns whether it was excluded."""
    if not code or not has_other(model, set(down(model)) | {code}):
        return False
    with _lock:
        _down[(model, code)] = time.time() + COOLDOWN
    return True
