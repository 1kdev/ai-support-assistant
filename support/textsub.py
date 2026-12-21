"""Replaces app and platform names in an answer from the cache with the selected project."""
import re

from support import projects


def _norm(text):
    return re.sub(r"\s+", "", text.lower())


def _pattern(name):
    # "Step Up" will match both "Step Up" and "step  up"
    return r"\s*".join(re.escape(p) for p in name.split())


_LINK = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+|https?://[^\s<>()\[\]«»\"]+|(?:www\.)?[\w-]+(?:\.[\w-]+)*\.[a-z]{2,}(?:/[^\s<>()\[\]«»\"]*)?", re.IGNORECASE)
# A description of the interface: twin projects have different ones, such an answer does not fit another project
_UI = re.compile(
    r"[\"“«][^\"“”«»\n]{2,60}[\"”»]|\w ?(?:>|→|›) ?\w|^\s*\d+[.)]\s|"
    r"\b(?:buttons?|tabs?|tap|taps|click|clicks|press|menus?|icons?|screens?|swipe|scroll|corner|toggle|settings?|section|"
    r"klik|ketuk|tombol|pulsa|toca|bot[oó]n|toque|bot[aã]o|cliquez|bouton)\b|"
    r"\b(?:кнопк|вкладк|нажм|нажать|нажима|меню|экран|раздел|настройк|иконк|значок|знач?к)", re.IGNORECASE | re.MULTILINE)

# App stores and installers: every project has its own
_APP = re.compile(r"play\.google|apps\.apple|chrome\.google|chromewebstore|\bt\.me/|\.apk\b", re.IGNORECASE)


def _names(project):
    """Every spelling of a project: (names, platform)."""
    return {project, projects.SCRIPT_NAMES.get(project, project), projects.KB_SECTIONS.get(project, project), *projects.ALIASES.get(project, ())}, projects.platform_of(project)


def rename(text, project):
    """Replaces names and platforms of the other projects of the group with the selected project."""
    own = projects.platform_of(project)
    mapping = {}                                   # "Step Up" and "StepUp": the pattern is built from every spelling
    for other in projects.PROJECTS:
        if projects.group_of(other) != projects.group_of(project) or other == project:
            continue
        aliases, platform = _names(other)
        if platform and own:
            mapping.setdefault(platform, own)
        mapping.update(dict.fromkeys(aliases, project))
    if own:
        mapping.update({alias: own for alias, platform in projects.PLATFORM_ALIASES.items() if platform != own})
    if not mapping:
        return text
    target = {_norm(name): new for name, new in mapping.items()}
    rx = re.compile(r"(?<!\w)(" + "|".join(_pattern(n) for n in sorted(mapping, key=len, reverse=True)) + r")(?!\w)", re.IGNORECASE)
    return rx.sub(lambda m: target[_norm(m.group(1))], text)


def _domain(link):
    host = re.sub(r"^https?://", "", link.lower()).split("/")[0].split("@")[-1]
    return ".".join(host.split(".")[-2:])


def _foreign(project):
    """Names of other projects and platforms."""
    own = projects.platform_of(project)
    names = {n for p in projects.PROJECTS if projects.group_of(p) == projects.group_of(project) and p != project for n in _names(p)[0]}
    names |= {pl for _, pl in projects.PROJECTS.values() if pl} | set(projects.CONTACTS)
    names |= {alias for alias, platform in projects.PLATFORM_ALIASES.items() if platform != own}
    return names - _names(project)[0] - {own}


def _swap_links(text, project):
    """Hides links and emails behind markers so that replacing names does not corrupt them. Support of another platform becomes the own one.
    Returns (text with markers, links, links without a replacement): other foreign pages, app stores and files."""
    own, others = projects.platform_of(project), _foreign(project)
    contact, email = projects.CONTACTS.get(own), projects.EMAILS.get(own)
    bare = lambda s: re.sub(r"^(?:https?://)?(?:www\.)?", "", s.lower()).rstrip("/")
    domains = {}
    for platform in set(projects.CONTACTS) | set(projects.EMAILS):
        domains[platform] = {_domain(x) for x in (projects.CONTACTS.get(platform), projects.EMAILS.get(platform)) if x}
    kept, bad = [], []

    def link(m):
        link = m.group(0)
        tail = link[len(link.rstrip(".,;:!?'")):]
        link = link[:len(link) - len(tail)]
        owner = next((p for p, d in domains.items() if _domain(link) in d), None)
        named = any(_norm(n) in re.sub(r"[\W_]+", "", link.lower()) for n in others)
        if (owner and owner != own) or (not owner and (named or _APP.search(link))):
            page = bare(projects.CONTACTS.get(owner, "")) if owner else ""
            if "@" in link and (email or contact):
                link = email or contact
            elif page and contact and bare(link) in (page, page.split("/")[0], _domain(page)):
                link = contact
            else:
                bad.append(len(kept))
        kept.append(link)
        return f"\x00{len(kept) - 1}\x00{tail}"

    return _LINK.sub(link, text), kept, bad


def _put_links(text, kept):
    return re.sub(r"\x00(\d+)\x00", lambda m: kept[int(m.group(1))], text)


def transfer(answer, project):
    """A saved answer of a twin project for the selected one: names, platform, support email and links are replaced by code.
    None if it does not fit: it describes the interface, or a foreign link or name would remain in it."""
    if _UI.search(answer):
        return None
    text, kept, bad = _swap_links(answer, project)
    out = rename(text, project)
    others = _foreign(project)
    mine = {w for n in _names(project)[0] | {projects.platform_of(project)} for w in n.split()}
    first = {n.split()[0] for n in others if len(n.split()[0]) > 1} - mine
    if bad or any(re.search(r"(?<!\w)" + _pattern(n) + r"(?!\w)", out, re.IGNORECASE) for n in others) \
            or any(re.search(r"(?<!\w)" + re.escape(w) + r"(?!\w)", out) for w in first):
        return None
    return _put_links(out, kept)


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
    answer, kept, bad = _swap_links(answer, project)
    for i in bad:                                          # other pages of a foreign platform: to the own support; app stores and the site stay
        if projects.CONTACTS.get(own) and any(_domain(kept[i]) == _domain(c) for p, c in projects.CONTACTS.items() if p != own):
            kept[i] = projects.CONTACTS[own]
    rx = re.compile(r"(?<!\w)(" + "|".join(_pattern(o) for o in sorted(others, key=len, reverse=True)) + r")(?!\w)", re.IGNORECASE)
    return _put_links(rx.sub(own, answer), kept)
