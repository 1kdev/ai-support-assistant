"""Короткие события для уведомлений в углу страницы: фоновые задачи (резервная копия, проверка качества, баланс)
кладут сюда сообщение, страница раз в несколько секунд спрашивает, что нового, и показывает его с переходом на нужную страницу."""
import threading
import time

_lock = threading.Lock()
_items = []          # [{"id", "t", "text", "target", "kind"}]
_next = 1
MAX = 50


def push(text, target=None, kind="info"):
    """target: куда ведёт нажатие, например {"settings": "backup"} или {"view": "cache"}."""
    global _next
    with _lock:
        _items.append({"id": _next, "t": time.time(), "text": text, "target": target or {}, "kind": kind})
        _next += 1
        del _items[:-MAX]
        return _next - 1


def since(last_id):
    with _lock:
        return [dict(i) for i in _items if i["id"] > last_id], (_items[-1]["id"] if _items else 0)
