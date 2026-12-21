"""Author attribution "by 1kdev" (https://github.com/1kdev). Required by the license: LICENSE, section 2, and the NOTICE file.

NOTICE: removing, hiding or altering the attribution, or this check, violates the project license
(LICENSE, section 2) and terminates the rights to use the Software.

The site works only if the attribution is in place: in the page templates, in LICENSE and in NOTICE. The check runs on every
request (the result is cached by file modification time). In the browser the attribution is additionally checked by app.js.
"""
import config
from services.i18n import current_lang, tr

AUTHOR = "1kdev"
URL = "https://github.com/" + AUTHOR
LABEL = "by " + AUTHOR
_LINK = f'href="{URL}"'
_FILES = {
    "templates/index.html": (_LINK, f">{LABEL}</a>", 'class="made-by"'),
    "templates/login.html": (_LINK, f">{LABEL}</a>", 'class="made-by"'),
    "LICENSE": (AUTHOR, URL, "Attribution"),
    "NOTICE": (AUTHOR, URL),
}
_cache = {"key": None, "ok": False}


def ok():
    """True if the author attribution is present in all files."""
    key = []
    for name in _FILES:
        try:
            key.append((name, (config.BASE_DIR / name).stat().st_mtime_ns))
        except OSError:
            key.append((name, None))
    key = tuple(key)
    if key == _cache["key"]:
        return _cache["ok"]
    good = True
    for name, needles in _FILES.items():
        try:
            text = (config.BASE_DIR / name).read_text(encoding="utf-8")
        except OSError:
            good = False
            break
        if not all(n in text for n in needles):
            good = False
            break
    _cache.update(key=key, ok=good)
    return good


def page():
    """HTML of the "site stopped" page, in the language of the current request."""
    return (
        "<!DOCTYPE html><html lang=\"" + current_lang() + "\"><meta charset=\"utf-8\"><title>Attribution required</title>"
        "<body style=\"font:16px system-ui;max-width:560px;margin:80px auto;padding:0 20px;line-height:1.5\">"
        "<h1>" + tr("Site stopped") + "</h1><p>" + tr("The author attribution is removed from the project:") + " <b>" + LABEL + "</b> "
        "(<a href=\"" + URL + "\">" + URL + "</a>). " + tr("It is required by the license (LICENSE, section 2, and the NOTICE file).") + "</p>"
        "<p>" + tr("Restore the attribution to make the site work again.") + "</p></body></html>"
    )
