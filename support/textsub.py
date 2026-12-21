"""Replaces app and platform names in an answer from the cache with the selected project."""
import re

from support import projects


def _norm(text):
    return re.sub(r"\s+", "", text.lower())


def _pattern(name):
    # "Step Up" will match both "Step Up" and "step  up"
    return r"\s*".join(re.escape(p) for p in name.split())


CONTACT_RX = re.compile(
    r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"                                   # email
    r"|(?:https?://)?(?:www\.)?[\w-]+(?:\.[\w-]+)*\.(?:com|id|net|io|ai)(?:/[^\s,;)]*[\w/])?",  # website
    re.IGNORECASE,
)


def _hide_contacts(answer, project):
    """Replaces any emails and links with the support page of the selected platform
    and hides them behind markers so that the name replacement does not corrupt them."""
    platform = projects.platform_of(project)
    link = projects.CONTACTS.get(platform) or platform
    saved = []

    def hide(_):
        saved.append(link)
        return f"\x00{len(saved) - 1}\x00"

    return CONTACT_RX.sub(hide, answer), saved


def _restore_contacts(text, saved):
    for i, link in enumerate(saved):
        text = text.replace(f"\x00{i}\x00", link)
    return text


def adapt_answer(answer, project):
    answer, saved = _hide_contacts(answer, project)
    group = projects.group_of(project)
    same_group = [n for n in projects.PROJECTS if projects.group_of(n) == group]

    mapping = {}   # normalised name -> what to replace it with (and the names themselves for the pattern)
    names = {}
    new_platform = projects.platform_of(project)

    for name in same_group:
        aliases = {name}
        aliases.add(projects.SCRIPT_NAMES.get(name, name))
        if name in projects.KB_SECTIONS:
            aliases.add(projects.KB_SECTIONS[name])
        for alias in aliases:
            mapping[_norm(alias)] = project
            names[_norm(alias)] = alias
        platform = projects.platform_of(name)
        if platform and new_platform:
            mapping[_norm(platform)] = new_platform
            names[_norm(platform)] = platform
    for old, new in projects.PLATFORM_ALIASES.items():
        mapping[_norm(old)] = new_platform or new
        names[_norm(old)] = old

    if not mapping:
        return _restore_contacts(answer, saved)

    keys = sorted(mapping, key=len, reverse=True)   # longest names first
    rx = re.compile(
        r"(?<!\w)(" + "|".join(_pattern(names[k]) for k in keys) + r")(?!\w)",
        re.IGNORECASE,
    )
    return _restore_contacts(rx.sub(lambda m: mapping[_norm(m.group(1))], answer), saved)

def services_in(text):
    """Which known third-party services are mentioned in the text (ignoring case and spaces)."""
    t = _norm(text)
    return {_norm(b) for b in projects.SERVICES if _norm(b) in t}

def fix_platform(answer, project):
    """Apps: the answer mentions only the platform of the selected app. Other platforms and their links are replaced."""
    own = projects.platform_of(project)
    if projects.group_of(project) != "apps" or not own:
        return answer
    others = {v[1] for v in projects.PROJECTS.values() if v[0] == "apps" and v[1] and v[1] != own}
    others = {o for o in others if o.lower() != own.lower()}
    own_link = projects.CONTACTS.get(own)
    for o in others:
        link = projects.CONTACTS.get(o)
        if link:
            host = re.escape(link.rstrip("/"))
            answer = re.sub(r"(?:https?://)?(?:www\.)?" + host + r"/?", own_link or own, answer, flags=re.IGNORECASE)
    rx = re.compile(r"(?<!\w)(" + "|".join(_pattern(o) for o in sorted(others, key=len, reverse=True)) + r")(?!\w)", re.IGNORECASE)
    return rx.sub(own, answer)
