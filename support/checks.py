"""Local check of an answer before it is sent to the client. Spends no tokens: everything is computed here, using your own rules.

What is checked:
- Markdown markup is left (**, #, `): the client would see the symbols;
- in chat the answer starts with a greeting, or has a long dash or emoji (as written in rules/chat.md);
- a link or email that is in no knowledge base, template or rule (a common sign of invention);
- looks like a promise or guarantee that cannot be given;
- the answer language differs from the client's, or Russian text got into the answer (an operator note);
- placeholders like [...] are left;
- the length is outside the selected range;
- the model answered with the UNKNOWN_MARK (config.UNKNOWN_MARK, the "I do not know" marker).
"""
import os
import re
import threading

import config
from services.i18n import tr
from support import prompt_builder

EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿️]")
URL = re.compile(r"https?://[^\s)\]>\"'«»]+|\b(?:www\.)?[a-z0-9][a-z0-9\-]*(?:\.[a-z0-9\-]+)*\.(?:com|org|net|io|me|id|app|co|info|pro|ru|uk|ng|in|ph|vn|asia|online|site|xyz|bz|cc)\b(?:/[^\s)\]>\"'«»]*)?", re.I)
MAIL = re.compile(r"[\w.+\-]+@[\w\-]+\.[\w.\-]+")
CYRILLIC_LANGS = {"Russian", "Ukrainian", "Belarusian", "Kazakh", "Bulgarian", "Serbian"}
GREETING = re.compile(
    r"^\W*(hello|hi|hey|dear|good\s+(morning|afternoon|evening|day)|greetings|здравствуйте|привет|добрый\s+(день|вечер)|доброе\s+утро|"
    r"hola|buen[oa]s|olá|ola|bom\s+dia|boa\s+(tarde|noite)|bonjour|bonsoir|salut|hallo|guten\s+(tag|morgen|abend)|ciao|buongiorno|"
    r"merhaba|selam|assalam\w*|halo|selamat|namaste|salam|bun[ăa]\s+ziua|bun[ăa]|dzie[nń]\s+dobry|xin\s+chào|สวัสดี|مرحبا|مرحباً|أهلا|أهلاً|اهلا|اهلاً|السلام)\b", re.I)
PROMISE = re.compile(   # promises that support cannot give: "we guarantee", "we will definitely fix it by tomorrow" (the Russian words are intentional: Russian-language clients)
    r"\bwe\s+guarantee\b|\b100\s*%\s*(?:guaranteed|fixed|working)|will\s+(?:definitely|certainly|surely)\s+(?:be\s+)?(?:fixed|refunded|compensated)|"
    r"гарантиру\w+|точно\s+(?:починим|исправим|вернём|вернем)|garantizamos|garantimos", re.I)
PLACEHOLDER = re.compile(r"\[\s*(?:\.{2,}|…+|x{2,}|todo|tbd)\s*\]", re.I)

# Allowed chat length (characters) for the preset options; a custom range is taken from the settings
CHAT_RANGES = {"rules": (200, 800), "short": (100, 350), "medium": (300, 800), "long": (700, 1500), "full": (1200, 2500)}

_lock = threading.Lock()
_known = {"stamp": None, "hosts": set(), "mails": set()}


def _host(url):
    url = re.sub(r"^https?://", "", url.lower()).split("/")[0].split("?")[0]
    return re.sub(r"^www\.", "", url).strip(".,;:")


def _sources():
    folders = [config.BASE_DIR / "rules", config.BASE_DIR / "kb", config.BASE_DIR / "examples", config.BASE_DIR / "scripts"]
    files = [p for folder in folders if folder.exists() for p in folder.iterdir() if p.suffix in (".md", ".csv", ".txt")]
    return files


def known_contacts():
    """All links and emails found in your texts: the answer may refer only to them."""
    files = _sources()
    stamp = tuple(sorted((str(p), int(p.stat().st_mtime)) for p in files))
    with _lock:
        if _known["stamp"] == stamp:
            return _known["hosts"], _known["mails"]
    hosts, mails = set(), set()
    for p in files:
        try:
            text = p.read_text(encoding="utf-8-sig")
        except OSError:
            continue
        hosts.update(_host(u) for u in URL.findall(text))
        mails.update(m.lower() for m in MAIL.findall(text))
    hosts.update(_host(c) for c in __import__("support.projects", fromlist=["CONTACTS"]).CONTACTS.values())
    mails.update(m.lower() for m in __import__("support.projects", fromlist=["EMAILS"]).EMAILS.values())
    with _lock:
        _known.update(stamp=stamp, hosts=hosts, mails=mails)
    return hosts, mails


# ---------- Repetition of earlier answers ----------
def _sentences(text):
    return [x.strip() for x in re.split(r"(?<=[.!?])\s+|\n+", text or "") if len(x.strip()) > 25]


def _shingles(text, n=5):
    words = re.findall(r"\w+", (text or "").lower())
    return {" ".join(words[i:i + n]) for i in range(max(0, len(words) - n + 1))}


def repeat_share(answer, previous):
    """How much the new answer repeats the earlier answers of the window (0..1): the share of sentences that were almost verbatim before.
    Spends no tokens. A repeated phrase inside different sentences also counts (the same hint with other words around it)."""
    from rapidfuzz import fuzz
    new = _sentences(answer)
    old = [x for a in previous for x in _sentences(a)]
    if not new or not old:
        return 0.0
    same = sum(1 for n in new if any(fuzz.token_set_ratio(n.lower(), o.lower()) >= 68 for o in old))
    share = same / len(new)
    old_sh = set().union(*[_shingles(a) for a in previous]) if previous else set()
    common = len(_shingles(answer) & old_sh)
    # absolute thresholds: two repeated sentences or one whole repeated phrase (4+ shared five-word runs in a row) already count as a repeat
    if same >= 2 or common >= 4:
        share = max(share, 0.5)
    return share


# ---------- Email strictly by template ----------
SIGN_WORDS = re.compile(
    r"regards|sincerely|best wishes|kind wishes|yours (?:truly|faithfully|sincerely)|cheers|respectfully|warm wishes"
    r"|с уважением|искренне|всего доброго|всего наилучшего|cordialmente|atentamente|saludos|un saludo|cordialement|salutations"
    r"|freundlichen|gr(?:ü|u)(?:ß|ss)en|hormat kami|salam hormat|salam|saygılar|cumprimentos|atenciosamente|abraços|"
    r"cordiali saluti|distinti saluti|met vriendelijke|z poważaniem|مع تحياتي|تحياتي|敬具|此致|trân trọng|ขอแสดงความนับถือ", re.I)
SIGN_NAME = re.compile(r"\b(?:alex|алекс|алексей)\b|support team|команда поддержки|equipo de soporte|tim dukungan|\bteam\b|\bsupport\b", re.I)
URL_SAFE = r"(?<![\w./@:-])"


def strip_signature(text, names=()):
    """The email ends with the last phrase of the template. Trailing additions ('Best regards, Alex, company ...') are removed."""
    lines = text.rstrip().split("\n")
    removed = 0
    while len(lines) > 1 and removed < 6:
        last = lines[-1].strip()
        if not last:
            lines.pop(); continue
        words = len(last.split())
        if words <= 4 and not re.search(r"[.!?]$", last) and any(n and n.lower() in last.lower() for n in tuple(names) + ("pebble", "nestly")):
            lines.pop(); removed += 1; continue       # a line with the company or app name: part of the signature
        if words <= 10 and (SIGN_WORDS.search(last) or (words <= 6 and SIGN_NAME.search(last) and not re.search(r"[.!?]$", last) or last.rstrip(",").strip().lower() in ("alex", "алекс"))):
            lines.pop(); removed += 1; continue
        break
    return "\n".join(lines).rstrip()


def clean_email(answer, project, group):
    """Brings the email to the template: no signature at the end, with the name of this very app (not Pebble Labs or Nestly) and without placeholders like [App Name]."""
    text = answer
    if project:
        text = re.sub(r"\[\s*(?:app|product)\s*name\s*\]", project, text, flags=re.I)
        if group == "apps":
            for wrong in ("Pebble Labs", "Pebble Labs", "Nestly"):
                text = re.sub(URL_SAFE + re.escape(wrong).replace("\\ ", r"\s*") + r"(?![\w]|\.[a-z])", project, text, flags=re.I)
    return strip_signature(text, (project,))


def _name_pattern(name):
    tokens = re.findall(r"[A-Z]+(?![a-z])|[A-Z][a-z]*|[a-z]+|\d+", name)
    return r"\s*".join(re.escape(t) for t in tokens)


def clean_app_names(answer, project, group):
    """An answer about the apps names exactly the selected project: names of other apps (StepUp etc.) and 'Pebble Labs' are replaced with it.
    Links and addresses are not touched."""
    if not project or group != "apps":
        return answer
    from support import projects
    norm = lambda x: re.sub(r"\W", "", x).lower()
    names = {n for n in projects.PROJECTS if projects.group_of(n) == "apps"} | set(projects.SCRIPT_NAMES.values()) | {"Pebble Labs", "Pebble Labs", "Nestly"}
    names = [n for n in names if norm(n) != norm(project)]
    names.sort(key=len, reverse=True)
    for n in names:
        answer = re.sub(URL_SAFE + _name_pattern(n) + r"(?![\w]|\.[a-z])", project, answer, flags=re.I)
    return answer


_DEV_SITE = re.compile(r"[^.!?\n]*\b(?:https?://)?(?:www\.|help\.)?pebble\.com\b[^\s]*[^.!?\n]*[.!?]?", re.I)


def strip_dev_site(answer, question):
    """The link to the developer site (pebblelabs.example: it lists other apps) is given in chat only if the client asked about the site or the developer."""
    if "pebblelabs.example" not in answer.lower() or re.search(r"pebble|web\s?site|\bsite\b|developer|company|сайт|разработчик", question, re.I):
        return answer
    text = _DEV_SITE.sub("", answer)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"(?m)^[ \t]+|[ \t]+$", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text or answer


# A stock question at the end ("Which option suits you better?", "Which step are you stuck on?"): the client answers it, which is extra work for the operator
_TAIL_Q = re.compile(r"(?:^|(?<=[.!?\n]))\s*(?:let me know |please let me know |tell me )?(?:which (?:option|one|step|of these|path|way|plan)|would you like|do you want|shall i|should i|"
                     r"is there anything else|anything else i can|what would you prefer|which would you prefer|would you prefer)[^.!?\n]*[.?!]\s*$", re.I)



_GREET_HEAD = re.compile(GREETING.pattern + r"[^.!?\n]{0,30}?[.!?,]+\s+", re.I)


def strip_greeting(answer):
    """Chat: removes a greeting at the start ('Hi there.', 'Hello!', 'Hola,'): the operator has already said hello.
    Leaves the answer alone if almost nothing remains after the greeting."""
    m = _GREET_HEAD.match(answer or "")
    if not m:
        return answer
    rest = answer[m.end():].lstrip()
    if len(rest) < 20:
        return answer
    return rest[0].upper() + rest[1:]

def strip_tail_question(answer):
    """Removes the last stock question to the client. Questions on the point ('Which phone do you use?') are left."""
    text = answer.rstrip()
    new = _TAIL_Q.sub("", text).rstrip()
    if new == text or len(new) < 0.5 * len(text):
        return answer
    return re.sub(r"\n{3,}", "\n\n", new).strip()


_META = re.compile(r"[^.!?\n]*(?:\boperator(?:'s|s)?\s+note\b|\bthe client(?:'s|s)?\s+(?:current |latest )?message\s+(?:says|is|only|just|contains))[^.!?\n]*[.!?]?", re.I)


def strip_meta(answer):
    """Removes sentences where the model talks aloud about the operator's note ('The operator's note doesn't give a clear correction...')."""
    if not re.search(r"\boperator(?:'s|s)?\s+note\b|\bthe client(?:'s|s)?\s+(?:current |latest )?message\s+(?:says|is|only|just|contains)", answer, re.I):
        return answer
    text = _META.sub("", answer)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"(?m)^[ \t]+|[ \t]+$", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text or answer


def trim_to(text, high):
    """Forcibly fits the text into `high` characters: first removes the last paragraphs, then the last sentences. Links and the start of the answer are not touched."""
    text = text.strip()
    if len(text) <= high:
        return text
    paras = text.split("\n\n")
    while len(paras) > 1 and len("\n\n".join(paras)) > high:
        paras.pop()
    out = "\n\n".join(paras)
    if len(out) > high:
        parts = re.split(r"(?<=[.!?])\s+(?=\S)", out)      # sentences (a paragraph may contain step lines: split by lines as well)
        while len(parts) > 1 and len(" ".join(parts)) > high:
            parts.pop()
        out = " ".join(parts) if len(parts) > 1 else out[:high].rsplit(" ", 1)[0]
        if "\n" in text and len(out) > high:
            out = out[:high].rsplit("\n", 1)[0]
    return out.strip()


def chat_range():
    name = getattr(config, "CHAT_LENGTH", "rules")
    if name == "custom":
        low = int(getattr(config, "CHAT_LENGTH_MIN", 300))
        return low, max(low, int(getattr(config, "CHAT_LENGTH_MAX", 800)))
    return CHAT_RANGES.get(name, CHAT_RANGES["rules"])


def check_answer(answer, mode="chat", language=""):
    """Returns {"ok": whether there are no warnings, "issues": [{"level": "warn" | "info", "code", "text"}]}."""
    text = (answer or "").strip()
    issues = []

    def add(level, code, message):
        issues.append({"level": level, "code": code, "text": message})

    if not text:
        return {"ok": False, "issues": [{"level": "warn", "code": "empty", "text": tr("The answer is empty.")}]}
    if config.UNKNOWN_MARK in text:
        add("warn", "unknown", tr("The model answered \"{mark}\": the knowledge base has no answer.", mark=config.UNKNOWN_MARK))
    if re.search(r"\*\*|^\s*#{1,6}\s|`|^\s*\|.+\|.+\|", text, re.M):    # flags passed separately: in Python 3.11+ a (?m) in the middle of an expression is an error
        add("warn", "markdown", tr("Markdown markup is left (**, #, `): the client will see these characters."))
    if PLACEHOLDER.search(text):
        add("warn", "placeholder", tr("Placeholders in brackets [...] are left: fill in what should be there."))
    if PROMISE.search(text):
        add("warn", "promise", tr("Looks like a promise or guarantee: this cannot be written."))

    hosts, mails = known_contacts()
    for url in dict.fromkeys(URL.findall(text)):
        if _host(url) not in hosts and not any(_host(url).endswith("." + h) for h in hosts):
            add("warn", "link", tr("The link {url} is not found in the knowledge base and templates: check that it is real.", url=url.rstrip(".,;")))
    for mail in dict.fromkeys(MAIL.findall(text)):
        if mail.lower() not in mails:
            add("warn", "mail", tr("The email {mail} is not found in the knowledge base and templates: it may be made up.", mail=mail))

    letters = [ch for ch in text if ch.isalpha()]
    if letters and language and language not in CYRILLIC_LANGS:
        cyr = sum(1 for ch in letters if "Ѐ" <= ch <= "ӿ")
        if cyr >= 4 and cyr / len(letters) > 0.05:
            add("warn", "russian", tr("The answer contains Russian text but the client does not write in Russian: your note may have got into the answer."))
    if language and language != "English":
        guess, score = prompt_builder.guess_language(text)
        if guess == "English" and score >= 4:
            add("warn", "language", tr("The answer came out in English but the client wrote in: {language}.", language=language))

    if mode == "chat":
        tail = re.split(r"(?<=[.!?])\s+", text)[-1] if text else ""
        if tail.rstrip().endswith(("?", "？", "؟")):
            add("warn", "question", tr("The answer ends with a question to the client: the client will answer it. Keep it only if the reply is needed to help right now."))
        if GREETING.search(text[:60]):
            add("warn", "greeting", tr("In chat the answer must not start with a greeting: the operator has already said hello."))
        if "—" in text or "–" in text:
            add("info", "dash", tr("We do not use the long dash in chat (chat rule)."))
        if EMOJI.search(text):
            add("info", "emoji", tr("The answer has emoji: by the chat rules we do not use them (except for clients from Latin America)."))
        low, high = chat_range()
        n = len(text)
        if n < low * 0.8 or n > high * 1.15:
            add("info", "length", tr("Length is {n} characters, the selected range is {low}–{high}.", n=n, low=low, high=high))
    return {"ok": not any(i["level"] == "warn" for i in issues), "issues": issues}


_HEDGE = re.compile(
    r"[^.!?\n]*(?:\b(?:can't|cannot|can not|unable to|not able to) (?:confirm|verify|promise|guarantee you|find)\b"
    r"|\b(?:from|in|according to) (?:the|our) (?:sources|knowledge base|documentation)\b"
    r"|\bI (?:don't|do not) have (?:a |any |the )?(?:verified |confirmed |exact |specific |precise |official )?(?:information|data|details|confirmation|cut-off|deadline|time|date|answer|figure)\b"
    r"|\b(?:not able|unable|can't|cannot) to (?:give|provide|tell|share|state)(?: you)? (?:a |the |an )?(?:specific|exact|precise|verified|definite)\b"
    r"|\bprefer not to guess\b|\binformation available to me\b|\bI'm not (?:sure|certain)\b"
    # Russian hedges: the model may still produce them when the operator notes are in Russian
    r"|не могу (?:подтвердить|гарантировать|обещать|проверить|точно сказать)"
    r"|у меня нет (?:информации|данных|подтверждения|точных)"
    r"|в (?:источниках|базе знаний|документации)"
    r"|no (?:puedo|podemos) (?:confirmar|garantizar|prometer|verificar)|no tengo (?:información|datos)"
    r"|não (?:posso|podemos) (?:confirmar|garantir|prometer)|não tenho (?:informação|informações|dados)"
    r"|je ne peux pas (?:confirmer|garantir)"
    r"|لا (?:أستطيع|يمكنني) (?:تأكيد|ضمان)|ليس لدي معلومات"
    r")[^.!?\n]*[.!?]?", re.I)


# A list item that lost its whole text: "2." or "-"
_BARE_ITEM = re.compile(r"^\s*(?:\d{1,3}\s*[.):]|[-•])\s*$")


def _keep_numbered(filter_fn, answer):
    """Applies a filter line by line. If only a bare "2." would remain of a list item, that item stays as it was."""
    out = []
    for line in (answer or "").split("\n"):
        new = filter_fn(line)
        out.append(line if _BARE_ITEM.match(new or "") and not _BARE_ITEM.match(line) else new)
    return "\n".join(out)


def count_items(text):
    """How many numbered questions ("1.", "2)") the client's text has; 0 if it is not a numbered list."""
    nums = [int(m.group(1)) for m in re.finditer(r"(?m)^\s*(\d{1,2})\s*[.)]\s*\S", text or "")]
    return max(nums) if nums and 1 in nums and max(nums) <= 40 else 0


def missing_items(answer, total):
    """Numbers from 1 to total that have no text in the answer (no "N." line, or nothing after the number)."""
    have = {int(m.group(1)) for m in re.finditer(r"(?m)^[ \t]*(\d{1,2})[ \t]*[.)][ \t]*\S{2,}", answer or "")}
    return [n for n in range(1, total + 1) if n not in have]


def strip_hedge(answer):
    """Chat: removes phrases like 'I cannot confirm from the sources', 'I have no information' (English). Leaves the text alone if too little would remain."""
    new = _keep_numbered(lambda line: _HEDGE.sub("", line), answer)
    new = re.sub(r"[ \t]{2,}", " ", new)
    new = re.sub(r"\n{3,}", "\n\n", new).strip()
    return new if len(new) >= 40 and len(new) >= 0.3 * len((answer or "").strip()) else answer


# Email: greeting and the name Alex in the client's language and script (an Arabic email gets neither "Hello," nor a Latin Alex)
EMAIL_GREETING = {
    "arabic": "مرحبًا،", "russian": "Здравствуйте,", "ukrainian": "Вітаю,", "spanish": "Hola,", "portuguese": "Olá,", "french": "Bonjour,",
    "german": "Hallo,", "italian": "Salve,", "turkish": "Merhaba,", "indonesian": "Halo,", "malay": "Helo,", "vietnamese": "Xin chào,",
    "thai": "สวัสดีครับ", "hindi": "नमस्ते,", "urdu": "السلام علیکم،", "persian": "سلام،", "bengali": "নমস্কার,", "polish": "Dzień dobry,",
    "dutch": "Hallo,", "romanian": "Bună ziua,", "czech": "Dobrý den,", "greek": "Γεια σας,", "hebrew": "שלום,", "chinese": "您好，",
    "japanese": "こんにちは、", "korean": "안녕하세요,", "kazakh": "Сәлеметсіз бе,", "uzbek": "Assalomu alaykum,", "swahili": "Habari,",
    "tagalog": "Kumusta,", "filipino": "Kumusta,", "azerbaijani": "Salam,", "hungarian": "Jó napot,",
}
EMAIL_NAME = {
    "arabic": "أليكس", "urdu": "ایلکس", "persian": "الکس", "russian": "Алекс", "ukrainian": "Алекс", "kazakh": "Алекс",
    "hindi": "एलेक्स", "bengali": "অ্যালেক্স", "thai": "อเล็กซ์", "greek": "Άλεξ", "hebrew": "אלכס", "chinese": "亚历克斯",
    "japanese": "アレックス", "korean": "알렉스",
}
NAME_FORMS = ("alex",) + tuple(EMAIL_NAME.values())


def _lang_key(language):
    low = (language or "").lower()
    return next((k for k in EMAIL_GREETING if k in low), "")


def localize_email(answer, language):
    """The first line of the email (the greeting) and the name Alex are translated into the client language if the model left them in English."""
    low = (language or "").lower()
    if "latin letters" in low or "hinglish" in low:      # Hindi in Latin letters: no Devanagari in the greeting and the name
        paras = answer.split("\n\n")
        if paras and re.fullmatch(r"\s*(?:hello|hi|dear\s+\w+|greetings|नमस्ते|नमस्कार)\s*[,!.،]?\s*", paras[0], re.I):
            paras[0] = "Namaste,"
        for i in range(min(3, len(paras))):
            for name in (EMAIL_NAME["hindi"], "अलेक्स", "ऐलेक्स"):
                paras[i] = paras[i].replace(name, "Alex")
        return "\n\n".join(paras)
    k = _lang_key(language)
    if not k or "english" in (language or "").lower():
        return answer
    paras = answer.split("\n\n")
    if paras and re.fullmatch(r"\s*(?:hello|hi|dear\s+\w+|greetings)\s*[,!.]?\s*", paras[0], re.I):
        paras[0] = EMAIL_GREETING[k]
    if k in EMAIL_NAME:
        for i in range(min(3, len(paras))):
            paras[i] = re.sub(r"\bAlex\b", EMAIL_NAME[k], paras[i])
    return "\n\n".join(paras)


# "Passed to the developers / we will contact you in this chat": such replies are never allowed (Russian patterns included for Russian-language clients)
_HANDOFF = re.compile(
    r"[^.!?\n]*(?:(?:\b(?:we|i)(?:'ve| have| will|'ll| are|'m| am)?\s+(?:already\s+)?|\b(?:has|have) been\s+|\b(?:was|is|are)\s+)\b(?:forward(?:ed|ing)?|pass(?:ed|ing)?|escalat(?:ed|ing)?|report(?:ed|ing)?|sen[dt]|relay(?:ed)?|hand(?:ed|ing)?)\b[^.!?\n]{0,60}\b(?:developers?|development team|dev team|tech(?:nical)? (?:team|department|specialists?)|engineers?|programmers?)\b"
    r"|\b(?:developers?|development team|dev team|tech(?:nical)? (?:team|department))\b[^.!?\n]{0,40}\b(?:will|would|are going to|is going to)\b[^.!?\n]{0,40}\b(?:look|check|fix|review|contact|investigate|get back)\b"
    r"|\bwill contact you (?:right )?here\b|\bcontact you (?:right )?here in this chat\b"
    r"|(?:передал[аи]?|передан[оа]?|переда[мё]м?|направил[аи]?|направлен[оа]?|отправил[аи]?)[^.!?\n]{0,50}разработчик\w*"
    r"|разработчик\w*[^.!?\n]{0,40}(?:передан|передал|свяжут|проверят|исправят|разберут))[^.!?\n]*[.!?]?", re.I)


def strip_handoff(answer):
    """Cuts sentences about handing the question over to developers; if the whole answer is like that, leaves it as is."""
    text = _keep_numbered(lambda line: _HANDOFF.sub("", line), answer)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"(?m)^[ \t]+|[ \t]+$", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text or answer


# The filters cut text by sentences, and a dot inside a link was taken for the end of a sentence, leaving a tail of the link
# ("there.com/en/contacts/"). So links and addresses are hidden while the filter runs.
_LINK = re.compile(r"(?:https?://|www\.)[^\s<>\"']*[^\s<>\"'.,;:!?)\]]|[\w.+-]+@[\w-]+(?:\.[\w-]+)+|\b(?:[\w-]+\.)+(?:com|net|org|io|ru|app|co)\b(?:/[^\s<>\"']*[^\s<>\"'.,;:!?)\]])?/?", re.I)


def _keep_links(fn, skip=""):
    def wrapped(answer, *args, **kwargs):
        links = []

        def hide(m):
            if skip and skip in m.group(0).lower():
                return m.group(0)
            links.append(m.group(0))
            return f"LINKTOKEN{len(links) - 1}Z"

        out = fn(_LINK.sub(hide, answer or ""), *args, **kwargs)
        def restore(m):
            i = int(m.group(1))                    # the client may have written LINKTOKEN99Z themselves: such a number is left as is
            return links[i] if 0 <= i < len(links) else m.group(0)
        return re.sub(r"LINKTOKEN(\d+)Z", restore, out)

    wrapped.__doc__ = fn.__doc__
    return wrapped


strip_handoff = _keep_links(strip_handoff)
strip_hedge = _keep_links(strip_hedge)
strip_tail_question = _keep_links(strip_tail_question)
strip_greeting = _keep_links(strip_greeting)
strip_meta = _keep_links(strip_meta)
strip_dev_site = _keep_links(strip_dev_site, skip="pebblelabs.example")
trim_to = _keep_links(trim_to)


def fit_points(text, high):
    """Fits into `high` characters without losing points: removes the last sentence of the longest paragraph (sentences with links stay)."""
    paras = text.split("\n\n")
    while len("\n\n".join(paras)) > high:
        best = None
        for i, para in enumerate(paras):
            parts = re.split(r"(?<=[.!?])\s+(?=[A-ZА-ЯЁ\"])", para)
            if len(parts) > 1 and "LINKTOKEN" not in parts[-1] and (best is None or len(para) > len(paras[best[0]])):
                best = (i, parts)
        if best is None:
            break
        paras[best[0]] = " ".join(best[1][:-1])
    return "\n\n".join(paras)


fit_points = _keep_links(fit_points)


# ---------- comparing facts without a model ----------
_URL = re.compile(r"(?:https?://|www\.)[^\s<>\"'()]+|[\w.+-]+@[\w-]+\.[\w.-]+|\b[\w-]+(?:\.[\w-]+)*\.(?:com|net|io|ai|org|id)\b(?:/[^\s<>\"'()]*)?", re.I)
_QUOTED = re.compile(r'"([^"\n]{2,60})"')
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")
_PATH = re.compile(r"[^\n.;:!?]*\s>\s[^\n.;:!?]*")


def _plain(text):
    text = (text or "").lower().translate(str.maketrans({"“": '"', "”": '"', "«": '"', "»": '"', "’": "'", "‘": "'", "→": ">", "›": ">"}))
    return re.sub(r"[ \t]+", " ", text)


def unsupported_facts(answer, seen, approved=""):
    """Specifics in the reply that are absent from the text the model saw (seen): links, numbers together with the next word,
    quoted names, "A > B" menu paths. Links and names are also looked up in the whole approved base (approved): they are real
    even if their article was not selected. Numbers only in `seen`: in another article the same number means something else.
    An empty list means everything was found. It does not prove the reply is right, but it shows where the model could have invented
    something; such replies are checked by a separate request."""
    text, source = _plain(answer), _plain(seen)
    known = source + "\n" + _plain(approved)
    out = []
    for m in _URL.finditer(text):
        link = re.sub(r"^(?:https?://)?(?:www\.)?", "", m.group(0)).rstrip("/.,")
        if link not in known:
            out.append(m.group(0))
    text = _URL.sub(" ", text)
    out += [q for q in (m.group(1).strip(" .,!?:") for m in _QUOTED.finditer(text)) if q and q not in known]
    for m in _PATH.finditer(text):
        steps = m.group(0).split(">")
        middle = [s.strip(' "\'*,') for s in steps[1:-1]]
        last = " ".join(re.findall(r"[^\W_]+", steps[-1])[:1])        # ordinary text may follow the last step
        out += [s for s in middle + [last] if s and s not in known]
    text = re.sub(r"(?m)^\s*\d{1,2}[.)]\s", " ", text)               # list item numbers
    for m in _NUMBER.finditer(text):
        number = m.group(0)
        spots = [s.end() for s in re.finditer(r"(?<![\d.,])" + re.escape(number) + r"(?![\d]|[.,]\d)", source)]
        word = re.match(r"[\s-]*([a-z]{3,})", text[m.end():])          # "5 minutes": the source must have "minute" near 5
        if word:
            spots = [s for s in spots if word.group(1)[:4] in source[s:s + 30]]
        if not spots:
            out.append((number + " " + (word.group(1) if word else "")).strip())
    return list(dict.fromkeys(out))
