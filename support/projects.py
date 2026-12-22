"""Projects, their groups and platforms. Everything is read from projects.json in the project root.

The file can be edited by hand or in the interface (Settings > Texts > "Projects"). Changes are picked up
without a restart: the file modification time is checked on every request.

Format:
  groups     group -> {"title", "kb": file in kb/, "words": words for selecting rules by headings, "kb_common": common sections of the base,
             "shared_answers": true if the projects are twins that differ only in interface, platform and support links: a cached answer of one
             then serves the others with names and links replaced}
  projects   list of {"name", "group", "platform", "detect": regular expressions for the project hint,
             "script_name": how the project is named in scripts/<group>.csv, "kb_section": how the section is named in kb/<file>,
             "aliases": other spellings of the name in templates and saved answers}
  platforms  platform -> {"contact": support page, "email": support email, "detect": regular expressions}
  platform_aliases, services (names of third-party services: a cached answer about another service does not fit)
"""
import json
import re as _re
import threading

import config
from services.i18n import tr

FILE = config.BASE_DIR / "projects.json"

GROUPS, GROUP_WORDS, PROJECTS, CONTACTS, SCRIPT_NAMES, KB_SECTIONS, PLATFORM_ALIASES = {}, {}, {}, {}, {}, {}, {}
SERVICES, KB_COMMON = [], []
EMAILS, ALIASES = {}, {}
SHARED = set()        # groups with "shared_answers"
_DETECT, _PLATFORM_WORDS = {}, {}
_lock = threading.Lock()
_mtime = None


class ProjectsError(ValueError):
    pass


def parse(text):
    """Validates the text of projects.json. Returns a dict or raises ProjectsError with a clear reason."""
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        raise ProjectsError(tr("JSON error, line {line}: {msg}", line=e.lineno, msg=e.msg)) from None
    if not isinstance(data, dict):         # a list or a number is valid JSON too: the clear error about "groups" below
        data = {}
    groups, items = data.get("groups"), data.get("projects")
    if not isinstance(groups, dict) or not groups:
        raise ProjectsError(tr("A \"groups\" section with at least one group is required."))
    if not isinstance(items, list) or not items:
        raise ProjectsError(tr("A \"projects\" list with at least one project is required."))
    for g, v in groups.items():
        if not _re.fullmatch(r"[a-z0-9_-]{1,40}", g):
            raise ProjectsError(tr("Group name \"{g}\": only lowercase Latin letters, digits, - and _.", g=g))
        if not isinstance(v, dict) or not str(v.get("kb", "")).endswith(".md") or "/" in str(v.get("kb")):
            raise ProjectsError(tr("Group \"{g}\" needs \"kb\": a knowledge-base file name like name.md.", g=g))
    names = set()
    for p in items:
        if not isinstance(p, dict) or not str(p.get("name", "")).strip():
            raise ProjectsError(tr("Every project needs a \"name\" field."))
        if p["name"] in names:
            raise ProjectsError(tr("Project \"{name}\" is listed twice.", name=p["name"]))
        names.add(p["name"])
        if p.get("group") not in groups:
            raise ProjectsError(tr("Project \"{name}\": group \"{group}\" is not described in \"groups\".", name=p["name"], group=p.get("group")))
        for rx in p.get("detect", []):
            try:
                _re.compile(rx)
            except _re.error as e:
                raise ProjectsError(tr("Project \"{name}\" has an invalid expression \"{rx}\": {err}", name=p["name"], rx=rx, err=e)) from None
    return data


def _apply(data):
    for d in (GROUPS, GROUP_WORDS, PROJECTS, CONTACTS, SCRIPT_NAMES, KB_SECTIONS, PLATFORM_ALIASES, _DETECT, _PLATFORM_WORDS):
        d.clear()
    SERVICES[:] = [str(b) for b in data.get("services", [])]
    KB_COMMON[:] = []
    SHARED.clear()
    EMAILS.clear()
    ALIASES.clear()
    for g, v in data["groups"].items():
        GROUPS[g] = v["kb"]
        if v.get("shared_answers") is True:
            SHARED.add(g)
        GROUP_WORDS[g] = tuple(w.lower() for w in v.get("words", [g]))
        KB_COMMON.extend(v.get("kb_common", []))
    for p in data["projects"]:
        PROJECTS[p["name"]] = (p["group"], p.get("platform", "") or "")
        if p.get("script_name"):
            SCRIPT_NAMES[p["name"]] = p["script_name"]
        if p.get("kb_section"):
            KB_SECTIONS[p["name"]] = p["kb_section"]
        ALIASES[p["name"]] = tuple(str(a) for a in p.get("aliases", []) if str(a).strip())
        _DETECT[p["name"]] = list(p.get("detect", []))
    for name, v in (data.get("platforms") or {}).items():
        if v.get("contact"):
            CONTACTS[name] = v["contact"]
        if v.get("email"):
            EMAILS[name] = v["email"]
        _PLATFORM_WORDS[name] = list(v.get("detect", [])) + [_re.escape(name.lower())]
    PLATFORM_ALIASES.update(data.get("platform_aliases") or {})


def refresh():
    """Re-reads projects.json if the file changed. An error in the file does not bring the site down: the previous version stays."""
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
            print(f"projects.json not applied: {e}")
        _mtime = m


refresh()


def group_of(project):
    return PROJECTS[project][0]


def platform_of(project):
    return PROJECTS[project][1]


# ---------- Project hint from the question text (local, spends no tokens) ----------

def guess(text, current=""):
    """Which project the client question resembles. Returns {"project", "candidates", "reason"} or None if the current project fits
    (or there is no confidence). The rule is simple: the project words ("detect") and its platform names in the text."""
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
        return None                     # the selected project fits too: do not interfere
    return {"project": candidates[0], "candidates": candidates, "reason": why.get(candidates[0], "")}
