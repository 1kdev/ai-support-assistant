"""Название и описание тикета из сырого текста. Только короткие правила и несколько похожих примеров."""
import re

from rapidfuzz import fuzz

import config
from support.prompt_builder import read_text

RULES = """You turn a raw support message into a bug ticket for developers.
Answer in exactly two lines:
TITLE: <one sentence, up to 12 words, no period>
DESCRIPTION: <1-2 sentences: what happened and what you have already tried>
ALWAYS write in Russian, even if the message is in English.
Just describe the symptoms and actions from the message. IT IS PROHIBITED to: draw conclusions about the cause, write “the problem is in the product/on the server side,” claim that something is missing or that there are no restrictions, evaluate the culprit. If the reason is not stated in the message, do not mention it.
Do not add facts that are not in the message: device model, app version, dates.
You can convey the essence in your own words, but don’t change the facts. Leave error codes, names of devices, apps and screens as in the message. No markdown."""

EXAMPLES_FILE = config.BASE_DIR / "examples" / "tickets.md"


def load_examples():
    text = read_text(EXAMPLES_FILE)
    out = []
    for block in re.split(r"^\s*---\s*$", text, flags=re.MULTILINE):
        m = re.search(r"^Input:(.*?)^Title:(.*?)^Description:(.*)", block, flags=re.DOTALL | re.MULTILINE)
        if m:
            raw, title, desc = (g.strip() for g in m.groups())
            if raw and title and desc:
                out.append((raw, title, " ".join(desc.split())))
    return out


def pick(raw, examples):
    count = getattr(config, "TICKET_EXAMPLES", 3)
    scored = sorted(examples, key=lambda e: fuzz.token_set_ratio(raw.lower(), e[0].lower()), reverse=True)
    return scored[:count]


def build_messages(raw, project=""):
    messages = [{"role": "system", "content": RULES}]
    for ex_raw, title, desc in pick(raw, load_examples()):
        messages.append({"role": "user", "content": ex_raw[:600]})
        messages.append({"role": "assistant", "content": f"TITLE: {title}\nDESCRIPTION: {desc}"})
    last = raw[:2000]
    if project:
        last = f"(Контекст: продукт {project}. Не вставляй это название в TITLE и DESCRIPTION.)\n" + last
    last += "\n\n(Ответь по формату TITLE/DESCRIPTION, строго на русском языке.)"
    messages.append({"role": "user", "content": last})
    return messages


def parse(text):
    title, desc = "", ""
    for line in text.splitlines():
        low = line.strip().lower()
        if low.startswith("title:"):
            title = line.split(":", 1)[1].strip()
        elif low.startswith("description:"):
            desc = line.split(":", 1)[1].strip()
        elif desc and line.strip():
            desc += " " + line.strip()
    if not title:
        lines = [l.strip() for l in text.splitlines() if l.strip()]
        title = lines[0] if lines else ""
        desc = desc or " ".join(lines[1:])
    return title, desc