"""Server-side UI localisation.

English strings are the source of truth and double as dictionary keys. Russian translations are
plain ``{english: russian}`` dicts named ``RU`` in the modules of ``services/lang/``; every module
there is merged automatically, so each part of the code base can own its own file.

    from services.i18n import tr
    return jsonify({"error": tr("Wrong password")})
"""
import contextlib
import importlib
import pkgutil
import threading

from flask import has_request_context, request

SUPPORTED = ("en", "ru")
DEFAULT = "en"

_RU = {}
_loaded = False
_forced = threading.local()      # language pinned for a background thread (see use_lang)


def _load():
    global _loaded
    if _loaded:
        return
    from services import lang
    for mod in pkgutil.iter_modules(lang.__path__):
        _RU.update(getattr(importlib.import_module(f"services.lang.{mod.name}"), "RU", {}))
    _loaded = True


def current_lang():
    """Language of the current request: the ``ui_lang`` cookie, else the browser's Accept-Language, else English."""
    if getattr(_forced, "lang", None):
        return _forced.lang
    if not has_request_context():
        return DEFAULT
    c = request.cookies.get("ui_lang")
    if c in SUPPORTED:
        return c
    return "ru" if request.accept_languages.best_match(SUPPORTED) == "ru" else DEFAULT


def tr(en, **params):
    """Translate an English UI string for the current request; ``{name}`` placeholders are filled from params."""
    _load()
    s = _RU.get(en, en) if current_lang() == "ru" else en
    return s.format(**params) if params else s


@contextlib.contextmanager
def use_lang(lang):
    """Pin the language in a background thread that runs outside a request (capture current_lang() in the request first)."""
    prev = getattr(_forced, "lang", None)
    _forced.lang = lang if lang in SUPPORTED else None
    try:
        yield
    finally:
        _forced.lang = prev


def lang_name():
    """English name of the UI language, for prompts that ask the model to write for the operator."""
    return "Russian" if current_lang() == "ru" else "English"
