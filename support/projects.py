"""Проекты, их группы и платформы. Всё берётся из файла projects.json в корне проекта.

Файл можно править вручную или в интерфейсе (Настройки → Тексты → «Проекты»). Изменения подхватываются
без перезапуска: при каждом запросе проверяется время изменения файла.

Формат:
  groups     группа -> {"title", "kb": файл в kb/, "words": слова для отбора правил по заголовкам, "kb_common": общие разделы базы}
  projects   список {"name", "group", "platform", "detect": регулярные выражения для подсказки проекта,
             "script_name": как проект назван в scripts/<группа>.csv, "kb_section": как назван раздел в kb/<файл>}
  platforms  платформа -> {"contact": страница поддержки, "detect": регулярные выражения}
  platform_aliases, services (названия сторонних сервисов: ответ из кэша про другой сервис не подходит)
"""
import json
import re as _re
import threading

import config

FILE = config.BASE_DIR / "projects.json"

GROUPS, GROUP_WORDS, PROJECTS, CONTACTS, SCRIPT_NAMES, KB_SECTIONS, PLATFORM_ALIASES = {}, {}, {}, {}, {}, {}, {}
SERVICES, KB_COMMON = [], []
_DETECT, _PLATFORM_WORDS = {}, {}
_lock = threading.Lock()
_mtime = None


class ProjectsError(ValueError):
    pass


def parse(text):
    """Проверяет текст projects.json. Возвращает словарь или бросает ProjectsError с понятной причиной."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ProjectsError(f"Ошибка в JSON, строка {e.lineno}: {e.msg}") from None
    groups, items = data.get("groups"), data.get("projects")
    if not isinstance(groups, dict) or not groups:
        raise ProjectsError("Нужен раздел \"groups\" хотя бы с одной группой.")
    if not isinstance(items, list) or not items:
        raise ProjectsError("Нужен список \"projects\" хотя бы с одним проектом.")
    for g, v in groups.items():
        if not _re.fullmatch(r"[a-z0-9_-]{1,40}", g):
            raise ProjectsError(f"Имя группы «{g}»: только латиница в нижнем регистре, цифры, - и _.")
        if not isinstance(v, dict) or not str(v.get("kb", "")).endswith(".md") or "/" in str(v.get("kb")):
            raise ProjectsError(f"У группы «{g}» нужен \"kb\": имя файла базы знаний вида name.md.")
    names = set()
    for p in items:
        if not isinstance(p, dict) or not str(p.get("name", "")).strip():
            raise ProjectsError("У каждого проекта нужно поле \"name\".")
        if p["name"] in names:
            raise ProjectsError(f"Проект «{p['name']}» указан дважды.")
        names.add(p["name"])
        if p.get("group") not in groups:
            raise ProjectsError(f"У проекта «{p['name']}» группа «{p.get('group')}» не описана в \"groups\".")
        for rx in p.get("detect", []):
            try:
                _re.compile(rx)
            except _re.error as e:
                raise ProjectsError(f"У проекта «{p['name']}» неверное выражение «{rx}»: {e}") from None
    return data


def _apply(data):
    for d in (GROUPS, GROUP_WORDS, PROJECTS, CONTACTS, SCRIPT_NAMES, KB_SECTIONS, PLATFORM_ALIASES, _DETECT, _PLATFORM_WORDS):
        d.clear()
    SERVICES[:] = [str(b) for b in data.get("services", [])]
    KB_COMMON[:] = []
    for g, v in data["groups"].items():
        GROUPS[g] = v["kb"]
        GROUP_WORDS[g] = tuple(w.lower() for w in v.get("words", [g]))
        KB_COMMON.extend(v.get("kb_common", []))
    for p in data["projects"]:
        PROJECTS[p["name"]] = (p["group"], p.get("platform", "") or "")
        if p.get("script_name"):
            SCRIPT_NAMES[p["name"]] = p["script_name"]
        if p.get("kb_section"):
            KB_SECTIONS[p["name"]] = p["kb_section"]
        _DETECT[p["name"]] = list(p.get("detect", []))
    for name, v in (data.get("platforms") or {}).items():
        if v.get("contact"):
            CONTACTS[name] = v["contact"]
        _PLATFORM_WORDS[name] = list(v.get("detect", [])) + [_re.escape(name.lower())]
    PLATFORM_ALIASES.update(data.get("platform_aliases") or {})


def refresh():
    """Перечитывает projects.json, если файл изменился. Ошибка в файле не роняет сайт: остаётся прошлая версия."""
    global _mtime
    try:
        m = FILE.stat().st_mtime
    except OSError:
        return
    if m == _mtime:
        return
    with _lock:
        if m == _mtime:
            return
        try:
            _apply(parse(FILE.read_text(encoding="utf-8")))
        except ProjectsError as e:
            if _mtime is None:
                raise RuntimeError(f"projects.json: {e}") from None
            print(f"projects.json не применён: {e}")
        _mtime = m


refresh()


def group_of(project):
    return PROJECTS[project][0]


def platform_of(project):
    return PROJECTS[project][1]


# ---------- Подсказка проекта по тексту вопроса (локально, токены не тратятся) ----------

def guess(text, current=""):
    """Какому проекту похож вопрос клиента. Возвращает {"project", "candidates", "reason"} или None, если текущий проект подходит
    (или уверенности нет). Правило простое: слова проекта ("detect") и названия его платформы в тексте."""
    low = (text or "").lower()
    if len(low) < 6:
        return None
    score, why = {}, {}

    def hit(patterns):
        return next((m.group(0) for p in patterns for m in [_re.search(p, low)] if m), None)

    for name in PROJECTS:
        points = 0
        found = hit(_DETECT.get(name, []))
        if found:
            points += 3
            why[name] = found
        platform = PROJECTS[name][1]
        found = hit(_PLATFORM_WORDS.get(platform, [])) if platform else None
        if found:
            points += 2
            why.setdefault(name, found)
        if points:
            score[name] = points
    if not score:
        return None
    best = max(score.values())
    if best < 2:
        return None
    candidates = [n for n, p in score.items() if p == best]
    if current in candidates or (current in score and score[current] >= best - 1):
        return None                     # выбранный проект тоже подходит: не мешаем
    return {"project": candidates[0], "candidates": candidates, "reason": why.get(candidates[0], "")}
