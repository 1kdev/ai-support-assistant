"""Language helpers for code that runs outside a request (background threads, bots).

``services.i18n.tr`` reads the language from the current request, so a worker thread would always get English.
Capture the language while still inside the request (``current_lang()``) and pass it to ``tr_in`` later.
"""
from services import i18n
from services.i18n import current_lang  # noqa: F401  (re-exported for convenience)


def tr_in(lang, en, **params):
    """Like ``tr`` but for an explicit language ("en" / "ru"), usable in threads and bots."""
    i18n._load()
    s = i18n._RU.get(en, en) if lang == "ru" else en
    return s.format(**params) if params else s


def language_name(lang=None):
    """English name of the interface language for use inside LLM prompts ("Russian" / "English")."""
    return "Russian" if (lang or i18n.current_lang()) == "ru" else "English"
