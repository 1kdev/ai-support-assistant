"""Подпись автора «by 1kdev» (https://github.com/1kdev). Требование лицензии: LICENSE, раздел 2, и файл NOTICE.

NOTICE: removing, hiding or altering the attribution, or this check, violates the project license
(LICENSE, section 2) and terminates the rights to use the Software.

Сайт работает, только если подпись на месте: в шаблонах страниц, в LICENSE и в NOTICE. Проверка идёт при каждом
запросе (результат кэшируется по времени изменения файлов). В браузере подпись дополнительно проверяет app.js.
"""
import config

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
    """True, если подпись автора на месте во всех файлах."""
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


PAGE = (
    "<!DOCTYPE html><html lang=\"ru\"><meta charset=\"utf-8\"><title>Attribution required</title>"
    "<body style=\"font:16px system-ui;max-width:560px;margin:80px auto;padding:0 20px;line-height:1.5\">"
    "<h1>Сайт остановлен</h1><p>Из проекта удалена подпись автора <b>" + LABEL + "</b> "
    "(<a href=\"" + URL + "\">" + URL + "</a>). Её требует лицензия (LICENSE, раздел 2, и файл NOTICE).</p>"
    "<p>Верните подпись, чтобы сайт снова работал.</p>"
    "<p lang=\"en\">The author attribution required by the license was removed. Restore it to run the app.</p></body></html>"
)
