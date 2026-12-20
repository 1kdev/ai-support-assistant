"""Локальная проверка ответа перед отправкой клиенту. Токены не тратит: всё считается здесь, по вашим же правилам.

Что проверяется:
- осталась разметка Markdown (**, #, `): клиент увидит символы;
- в чате ответ начинается с приветствия, есть длинное тире или эмодзи (так написано в rules/chat.md);
- ссылка или почта, которых нет ни в базе знаний, ни в шаблонах, ни в правилах (частый признак выдумки);
- похоже на обещание или гарантию, которых дать нельзя;
- язык ответа не тот, что у клиента, или в ответ попал русский текст (пометка оператора);
- остались заготовки вида [...];
- длина вне выбранного диапазона;
- модель ответила «НЕ_ЗНАЮ».
"""
import os
import re
import threading

import config
from support import prompt_builder

EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿️]")
URL = re.compile(r"https?://[^\s)\]>\"'«»]+|\b(?:www\.)?[a-z0-9][a-z0-9\-]*(?:\.[a-z0-9\-]+)*\.(?:com|org|net|io|me|id|app|co|info|pro|ru|uk|ng|in|ph|vn|asia|online|site|xyz|bz|cc)\b(?:/[^\s)\]>\"'«»]*)?", re.I)
MAIL = re.compile(r"[\w.+\-]+@[\w\-]+\.[\w.\-]+")
CYRILLIC_LANGS = {"Russian", "Ukrainian", "Belarusian", "Kazakh", "Bulgarian", "Serbian"}
GREETING = re.compile(
    r"^\W*(hello|hi|hey|dear|good\s+(morning|afternoon|evening|day)|greetings|здравствуйте|привет|добрый\s+(день|вечер)|доброе\s+утро|"
    r"hola|buen[oa]s|olá|ola|bom\s+dia|boa\s+(tarde|noite)|bonjour|bonsoir|salut|hallo|guten\s+(tag|morgen|abend)|ciao|buongiorno|"
    r"merhaba|selam|assalam\w*|halo|selamat|namaste|salam|bun[ăa]\s+ziua|bun[ăa]|dzie[nń]\s+dobry|xin\s+chào|สวัสดี|مرحبا|مرحباً|أهلا|أهلاً|اهلا|اهلاً|السلام)\b", re.I)
PROMISE = re.compile(   # обещания, которых поддержка дать не может: «гарантируем», «точно починим к завтра»
    r"\bwe\s+guarantee\b|\b100\s*%\s*(?:guaranteed|fixed|working)|will\s+(?:definitely|certainly|surely)\s+(?:be\s+)?(?:fixed|refunded|compensated)|"
    r"гарантиру\w+|точно\s+(?:починим|исправим|вернём|вернем)|garantizamos|garantimos", re.I)
PLACEHOLDER = re.compile(r"\[\s*(?:\.{2,}|…+|x{2,}|todo|tbd)\s*\]", re.I)

# Допустимая длина чата (знаков) для готовых вариантов; для «своего диапазона» берётся из настроек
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
    """Все ссылки и почты, которые встречаются в ваших текстах: ответ может ссылаться только на них."""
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
    with _lock:
        _known.update(stamp=stamp, hosts=hosts, mails=mails)
    return hosts, mails


# ---------- Повтор прежних ответов ----------
def _sentences(text):
    return [x.strip() for x in re.split(r"(?<=[.!?])\s+|\n+", text or "") if len(x.strip()) > 25]


def _shingles(text, n=5):
    words = re.findall(r"\w+", (text or "").lower())
    return {" ".join(words[i:i + n]) for i in range(max(0, len(words) - n + 1))}


def repeat_share(answer, previous):
    """Насколько новый ответ повторяет прежние ответы окна (0..1): доля предложений, почти дословно бывших раньше.
    Токены не тратятся. Учитывается и повтор оборота внутри разных предложений (одна и та же подсказка другими словами вокруг)."""
    from rapidfuzz import fuzz
    new = _sentences(answer)
    old = [x for a in previous for x in _sentences(a)]
    if not new or not old:
        return 0.0
    same = sum(1 for n in new if any(fuzz.token_set_ratio(n.lower(), o.lower()) >= 68 for o in old))
    share = same / len(new)
    old_sh = set().union(*[_shingles(a) for a in previous]) if previous else set()
    common = len(_shingles(answer) & old_sh)
    # абсолютные пороги: два повторённых предложения или целая повторённая фраза (4+ общих пятёрки слов подряд) уже повтор
    if same >= 2 or common >= 4:
        share = max(share, 0.5)
    return share


# ---------- Письмо строго по шаблону ----------
SIGN_WORDS = re.compile(
    r"regards|sincerely|best wishes|kind wishes|yours (?:truly|faithfully|sincerely)|cheers|respectfully|warm wishes"
    r"|с уважением|искренне|всего доброго|всего наилучшего|cordialmente|atentamente|saludos|un saludo|cordialement|salutations"
    r"|freundlichen|gr(?:ü|u)(?:ß|ss)en|hormat kami|salam hormat|salam|saygılar|cumprimentos|atenciosamente|abraços|"
    r"cordiali saluti|distinti saluti|met vriendelijke|z poważaniem|مع تحياتي|تحياتي|敬具|此致|trân trọng|ขอแสดงความนับถือ", re.I)
SIGN_NAME = re.compile(r"\b(?:alex|алекс|алексей)\b|support team|команда поддержки|equipo de soporte|tim dukungan|\bteam\b|\bsupport\b", re.I)
URL_SAFE = r"(?<![\w./@:-])"


def strip_signature(text, names=()):
    """Письмо заканчивается последней фразой шаблона. Приписки в конце («С уважением, Алекс, компания …») убираются."""
    lines = text.rstrip().split("\n")
    removed = 0
    while len(lines) > 1 and removed < 6:
        last = lines[-1].strip()
        if not last:
            lines.pop(); continue
        words = len(last.split())
        if words <= 4 and not re.search(r"[.!?]$", last) and any(n and n.lower() in last.lower() for n in tuple(names) + ("pebble", "nestly")):
            lines.pop(); removed += 1; continue       # строка с названием компании или приложения: часть подписи
        if words <= 10 and (SIGN_WORDS.search(last) or (words <= 6 and SIGN_NAME.search(last) and not re.search(r"[.!?]$", last) or last.rstrip(",").strip().lower() in ("alex", "алекс"))):
            lines.pop(); removed += 1; continue
        break
    return "\n".join(lines).rstrip()


def clean_email(answer, project, group):
    """Приводит письмо к шаблону: без подписи в конце, с названием именно этого приложения (а не Pebble Labs или Nestly) и без заготовок вроде [App Name]."""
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
    """Ответ про приложения называет именно выбранный проект: названия других приложений (StepUp и т.п.) и «Pebble Labs» заменяются на него.
    Ссылки и адреса не трогаются."""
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
    """Ссылку на сайт разработчика (pebblelabs.example: там список других приложений) в чате даём, только если клиент сам спросил про сайт или разработчика."""
    if "pebblelabs.example" not in answer.lower() or re.search(r"pebble|web\s?site|\bsite\b|developer|company|сайт|разработчик", question, re.I):
        return answer
    text = _DEV_SITE.sub("", answer)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"(?m)^[ \t]+|[ \t]+$", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text or answer


# Дежурный вопрос в конце («Which option suits you better?», «Which step are you stuck on?»): клиент на него отвечает, оператору лишняя работа
_TAIL_Q = re.compile(r"(?:^|(?<=[.!?\n]))\s*(?:let me know |please let me know |tell me )?(?:which (?:option|one|step|of these|path|way|plan)|would you like|do you want|shall i|should i|"
                     r"is there anything else|anything else i can|what would you prefer|which would you prefer|would you prefer)[^.!?\n]*[.?!]\s*$", re.I)



_GREET_HEAD = re.compile(GREETING.pattern + r"[^.!?\n]{0,30}?[.!?,]+\s+", re.I)


def strip_greeting(answer):
    """Чат: убирает приветствие в начале («Hi there.», «Hello!», «Hola,»): оператор уже поздоровался.
    Не трогает ответ, если после приветствия почти ничего не остаётся."""
    m = _GREET_HEAD.match(answer or "")
    if not m:
        return answer
    rest = answer[m.end():].lstrip()
    if len(rest) < 20:
        return answer
    return rest[0].upper() + rest[1:]

def strip_tail_question(answer):
    """Убирает последний дежурный вопрос клиенту. Вопросы по делу («Which phone do you use?») не трогает."""
    text = answer.rstrip()
    new = _TAIL_Q.sub("", text).rstrip()
    if new == text or len(new) < 0.5 * len(text):
        return answer
    return re.sub(r"\n{3,}", "\n\n", new).strip()


_META = re.compile(r"[^.!?\n]*(?:\boperator(?:'s|s)?\s+note\b|\bthe client(?:'s|s)?\s+(?:current |latest )?message\s+(?:says|is|only|just|contains))[^.!?\n]*[.!?]?", re.I)


def strip_meta(answer):
    """Убирает предложения, где модель вслух говорит о приписке оператора («The operator's note doesn't give a clear correction…»)."""
    if not re.search(r"\boperator(?:'s|s)?\s+note\b|\bthe client(?:'s|s)?\s+(?:current |latest )?message\s+(?:says|is|only|just|contains)", answer, re.I):
        return answer
    text = _META.sub("", answer)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"(?m)^[ \t]+|[ \t]+$", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text or answer


def trim_to(text, high):
    """Жёстко укладывает текст в high знаков: сначала убирает последние абзацы, затем последние предложения. Ссылки и начало ответа не трогает."""
    text = text.strip()
    if len(text) <= high:
        return text
    paras = text.split("\n\n")
    while len(paras) > 1 and len("\n\n".join(paras)) > high:
        paras.pop()
    out = "\n\n".join(paras)
    if len(out) > high:
        parts = re.split(r"(?<=[.!?])\s+(?=\S)", out)      # предложения (абзац может содержать строки шагов: делим и по строкам)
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
    """Возвращает {"ok": нет ли предупреждений, "issues": [{"level": "warn" | "info", "code", "text"}]}."""
    text = (answer or "").strip()
    issues = []

    def add(level, code, message):
        issues.append({"level": level, "code": code, "text": message})

    if not text:
        return {"ok": False, "issues": [{"level": "warn", "code": "empty", "text": "Ответ пустой."}]}
    if config.UNKNOWN_MARK in text:
        add("warn", "unknown", "Модель ответила «НЕ_ЗНАЮ»: в базе знаний нет ответа.")
    if re.search(r"\*\*|^\s*#{1,6}\s|`|^\s*\|.+\|.+\|", text, re.M):    # флаг отдельно: в Python 3.11+ (?m) посреди выражения — ошибка
        add("warn", "markdown", "Осталась разметка Markdown (**, #, `): клиент увидит эти символы.")
    if PLACEHOLDER.search(text):
        add("warn", "placeholder", "Остались заготовки в скобках [...]: впишите, что должно быть вместо них.")
    if PROMISE.search(text):
        add("warn", "promise", "Похоже на обещание или гарантию: так писать нельзя.")

    hosts, mails = known_contacts()
    for url in dict.fromkeys(URL.findall(text)):
        if _host(url) not in hosts and not any(_host(url).endswith("." + h) for h in hosts):
            add("warn", "link", f"Ссылка {url.rstrip('.,;')} не встречается в базе знаний и шаблонах: проверьте, что она настоящая.")
    for mail in dict.fromkeys(MAIL.findall(text)):
        if mail.lower() not in mails:
            add("warn", "mail", f"Почта {mail} не встречается в базе знаний и шаблонах: возможно, выдумана.")

    letters = [ch for ch in text if ch.isalpha()]
    if letters and language and language not in CYRILLIC_LANGS:
        cyr = sum(1 for ch in letters if "Ѐ" <= ch <= "ӿ")
        if cyr >= 4 and cyr / len(letters) > 0.05:
            add("warn", "russian", "В ответе есть русский текст, а клиент пишет не по-русски: возможно, в ответ попала ваша пометка.")
    if language and language != "English":
        guess, score = prompt_builder.guess_language(text)
        if guess == "English" and score >= 4:
            add("warn", "language", f"Ответ получился на английском, а клиент писал на языке: {language}.")

    if mode == "chat":
        tail = re.split(r"(?<=[.!?])\s+", text)[-1] if text else ""
        if tail.rstrip().endswith(("?", "？", "؟")):
            add("warn", "question", "Ответ заканчивается вопросом клиенту: клиент на него ответит. Оставьте, только если ответ нужен, чтобы помочь сейчас.")
        if GREETING.search(text[:60]):
            add("warn", "greeting", "В чате ответ не должен начинаться с приветствия: оператор уже поздоровался.")
        if "—" in text or "–" in text:
            add("info", "dash", "В чате не используем длинное тире (правило чата).")
        if EMOJI.search(text):
            add("info", "emoji", "В ответе эмодзи: по правилам чата их не ставим (кроме клиентов из Латинской Америки).")
        low, high = chat_range()
        n = len(text)
        if n < low * 0.8 or n > high * 1.15:
            add("info", "length", f"Длина {n} знаков, выбранный диапазон {low}–{high}.")
    return {"ok": not any(i["level"] == "warn" for i in issues), "issues": issues}


_HEDGE = re.compile(
    r"[^.!?\n]*(?:\b(?:can't|cannot|can not|unable to|not able to) (?:confirm|verify|promise|guarantee you|find)\b"
    r"|\b(?:from|in|according to) (?:the|our) (?:sources|knowledge base|documentation)\b"
    r"|\bI (?:don't|do not) have (?:a |any |the )?(?:verified |confirmed |exact |specific |precise |official )?(?:information|data|details|confirmation|cut-off|deadline|time|date|answer|figure)\b"
    r"|\b(?:not able|unable|can't|cannot) to (?:give|provide|tell|share|state)(?: you)? (?:a |the |an )?(?:specific|exact|precise|verified|definite)\b"
    r"|\bprefer not to guess\b|\binformation available to me\b|\bI'm not (?:sure|certain)\b"
    r"|не могу (?:подтвердить|гарантировать|обещать|проверить|точно сказать)"
    r"|у меня нет (?:информации|данных|подтверждения|точных)"
    r"|в (?:источниках|базе знаний|документации)"
    r"|no (?:puedo|podemos) (?:confirmar|garantizar|prometer|verificar)|no tengo (?:información|datos)"
    r"|não (?:posso|podemos) (?:confirmar|garantir|prometer)|não tenho (?:informação|informações|dados)"
    r"|je ne peux pas (?:confirmer|garantir)"
    r"|لا (?:أستطيع|يمكنني) (?:تأكيد|ضمان)|ليس لدي معلومات"
    r")[^.!?\n]*[.!?]?", re.I)


def strip_hedge(answer):
    """Чат: убирает фразы «не могу подтвердить по источникам», «у меня нет информации» (английский). Не трогает, если останется мало."""
    new = _HEDGE.sub("", answer or "")
    new = re.sub(r"[ \t]{2,}", " ", new)
    new = re.sub(r"\n{3,}", "\n\n", new).strip()
    return new if len(new) >= 40 and len(new) >= 0.3 * len((answer or "").strip()) else answer


# Письмо: приветствие и имя Alex на языке и в алфавите клиента (в арабском письме не «Hello,» и не латинское Alex)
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
    """Первая строка письма-приветствие и имя Alex переводятся на язык клиента, если модель оставила их по-английски."""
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


# «Передали разработчикам / мы свяжемся с вами в этом чате»: так отвечать нельзя никогда
_HANDOFF = re.compile(
    r"[^.!?\n]*(?:(?:\b(?:we|i)(?:'ve| have| will|'ll| are|'m| am)?\s+(?:already\s+)?|\b(?:has|have) been\s+|\b(?:was|is|are)\s+)\b(?:forward(?:ed|ing)?|pass(?:ed|ing)?|escalat(?:ed|ing)?|report(?:ed|ing)?|sen[dt]|relay(?:ed)?|hand(?:ed|ing)?)\b[^.!?\n]{0,60}\b(?:developers?|development team|dev team|tech(?:nical)? (?:team|department|specialists?)|engineers?|programmers?)\b"
    r"|\b(?:developers?|development team|dev team|tech(?:nical)? (?:team|department))\b[^.!?\n]{0,40}\b(?:will|would|are going to|is going to)\b[^.!?\n]{0,40}\b(?:look|check|fix|review|contact|investigate|get back)\b"
    r"|\bwill contact you (?:right )?here\b|\bcontact you (?:right )?here in this chat\b"
    r"|(?:передал[аи]?|передан[оа]?|переда[мё]м?|направил[аи]?|направлен[оа]?|отправил[аи]?)[^.!?\n]{0,50}разработчик\w*"
    r"|разработчик\w*[^.!?\n]{0,40}(?:передан|передал|свяжут|проверят|исправят|разберут))[^.!?\n]*[.!?]?", re.I)


def strip_handoff(answer):
    """Вырезает предложения о передаче вопроса разработчикам; если ответ целиком такой, оставляет его как есть."""
    text = _HANDOFF.sub("", answer)
    text = re.sub(r"[ \t]{2,}", " ", text)
    text = re.sub(r"(?m)^[ \t]+|[ \t]+$", "", text)
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    return text or answer


# Фильтры режут текст по предложениям, а точка внутри ссылки принималась за конец предложения и от ссылки оставался хвост
# («there.com/en/contacts/»). Поэтому на время фильтра ссылки и адреса прячутся.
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
            i = int(m.group(1))                    # клиент мог сам написать LINKTOKEN99Z: такой номер оставляем как есть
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
    """Укладывает в high знаков, не теряя пунктов: убирает последнее предложение самого длинного абзаца (предложения со ссылками остаются)."""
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
