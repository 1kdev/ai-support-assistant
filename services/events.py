"""Short events for the notifications in the page corner: background jobs (backup, quality check, balance)
put a message here, the page asks every few seconds what is new and shows it with a link to the relevant page.

Messages are stored as an English template plus parameters (background threads have no request language);
they are translated with tr() when the page fetches them, so each user sees them in their own language."""
import threading
import time

from services.i18n import tr

_lock = threading.Lock()
_items = []          # [{"id", "t", "text", "params", "target", "kind"}]
_next = 1
MAX = 50


def push(text, target=None, kind="info", **params):
    """text: English template with {name} placeholders filled from params (translated when served).
    target: where a click leads, e.g. {"settings": "backup"} or {"view": "cache"}."""
    global _next
    with _lock:
        _items.append({"id": _next, "t": time.time(), "text": text, "params": params, "target": target or {}, "kind": kind})
        _next += 1
        del _items[:-MAX]
        return _next - 1


def _render(item):
    out = {k: v for k, v in item.items() if k != "params"}
    params = {k: (tr(v) if isinstance(v, str) else v) for k, v in item.get("params", {}).items()}
    out["text"] = tr(item["text"], **params)
    return out


def since(last_id):
    """Events newer than last_id, translated for the current request, and the latest event id."""
    with _lock:
        return [_render(i) for i in _items if i["id"] > last_id], (_items[-1]["id"] if _items else 0)
