"""Grounds of an answer: which recorded facts it stands on.

Before the reply the model writes a hidden block: facts with exact quotes (F), conclusions drawn from them (D) and what the sources
do not contain (N). Neither the client nor the stream on the screen sees the block. The code checks that every quote really is in what
the model received, so an invented quote is visible without a second request. A conclusion is shown to the operator together with its
quotes; gaps go to the report. The code does not check that a conclusion is right: that is the operator's decision.
"""
import re

from rapidfuzz import fuzz

from services.i18n import tr

OPEN, CLOSE = "<grounds>", "</grounds>"
TOKENS = 450                 # token allowance for the block on top of the reply length
QUOTE_MATCH = 92             # similarity (0-100): the model may lose a quote mark or a sign, but not a word
MIN_QUOTE = 8                # a shorter "quote" would be found in any text



def note(language, mark):
    """The instruction for the model. language: the operator's language for D and N lines; mark: the "no answer" marker."""
    return f"""GROUNDS (hidden from the client; checked by a program). Before the reply write this block, then the reply itself right after it:
{OPEN}
F | "<exact quote from the sources, 4 to 20 words, copied character by character>"
D | <a conclusion you make, in {language}, one short sentence> | "<exact quote>" | "<exact quote>"
N | <a product fact the client directly ASKED about that the sources do not contain, in {language}, one short phrase>
{CLOSE}
1 to 6 lines in total, only those the reply needs; no F line for greetings, empathy or advice to send a screenshot, no N line for details nobody asked about. The product is always the one named in this request. A quote is one continuous piece without "..." and without a comment where it is from. The block is not part of the reply: whatever language the reply is in, copy the quotes untranslated from the knowledge base, templates, app guide, operator rules or verified answers, never from the client's message, the conversation or examples.
How to use it:
- State a product fact in the reply only if it is on an F or D line.
- If no source answers directly but the answer FOLLOWS from recorded facts (arithmetic, a condition that covers the client's case), make the conclusion: write it on a D line with every quote it stands on and answer the client with it.
- A D line is only for something NO source says directly. If a source says it, even in other words or another language, that is an F line. Most replies need no D line.
- Amounts, prices, fees, deadlines, limits, refunds, promises, availability in a country, taxes and law are only quoted, never guessed; plain arithmetic and comparison with quoted numbers is allowed on a D line. Never carry a feature of one product or plan over to another.
- "The sources do not mention it" is not "it does not exist": such a thing goes on an N line, never on a D line, and the reply says neither yes nor no about it.
- Questions that the restrictions and operator rules already settle are answered by them: no N line for these.
- If the main thing the client asks is on an N line but the sources hold a related fact that helps, reply with that fact. Only when there is no such fact, the reply after the block is exactly {mark}.
- When the client asks several things and one of them is on an N line, never leave it out silently: answer the others and add one plain sentence that names this point and says it needs to be clarified separately. Do not guess the answer and do not promise a date."""


_BLOCK = re.compile(r"<\s*grounds\s*>(.*?)<\s*/\s*grounds\s*>\s*", re.I | re.S)
_TAG = re.compile(r"<\s*/?\s*grounds\s*>", re.I)
_LINE = re.compile(r"^\s*(?:[-*]\s*)?([FDN])\s*\|\s*(.+?)\s*$")


def split(text):
    """Splits the model output into (text for the client, block lines). Without a block, or with an unclosed one, the reply is not lost."""
    text = text or ""
    lines = [l for m in _BLOCK.finditer(text) for l in m.group(1).split("\n")]
    rest = _BLOCK.sub("", text)
    if _TAG.search(rest):                    # the model forgot to close or open the block: service lines are recognised by their look
        kept = []
        for line in _TAG.sub("\n", rest).split("\n"):
            (lines if _LINE.match(line) else kept).append(line)
        rest = "\n".join(kept)
    return rest.strip() if lines or rest != text else text, [l.strip() for l in lines if _LINE.match(l)]


class Stream:
    """Lets only the reply text through to the screen: the grounds block is held back until it is closed."""

    def __init__(self):
        self.buf, self.state = "", "start"   # start: not clear yet, block: inside the block, open: the reply follows

    def feed(self, piece):
        if self.state == "open":
            return piece
        self.buf += piece
        if self.state == "start":
            head = self.buf.lstrip().lower()
            if head.startswith(OPEN):
                self.state = "block"
            elif OPEN.startswith(head):
                return ""
            else:
                self.state = "open"
                return self.buf
        at = self.buf.lower().find(CLOSE)
        if at < 0:
            return ""
        rest = self.buf[at + len(CLOSE):].lstrip()
        if rest:                             # blank lines after the block may come with the next piece
            self.state = "open"
        return rest


def _norm(text):
    text = (text or "").lower().translate(str.maketrans({"“": '"', "”": '"', "«": '"', "»": '"', "’": "'", "‘": "'", "→": ">", "—": "-", "–": "-"}))
    return re.sub(r"[\s\"*_`]+", " ", text).strip(" .,;:")


def found(quote, corpus):
    """Whether the quote is in the sources. corpus has already gone through _norm. Every number of the quote must be at the place found."""
    q = _norm(quote)
    if len(q) < MIN_QUOTE:
        return False
    if q in corpus:
        return True
    hit = fuzz.partial_ratio_alignment(q, corpus, score_cutoff=QUOTE_MATCH)
    if not hit:
        return False
    place = corpus[max(0, hit.dest_start - 3):hit.dest_end + 3]
    numbers = lambda t: re.findall(r"\d+(?:[.,]\d+)*", t)
    negations = lambda t: set(re.findall(r"\b(?:not|no|never|cannot|can't|don't|doesn't|only|не|нет|нельзя|только)\b", t))
    return all(n in numbers(place) for n in numbers(q)) and negations(q) == negations(corpus[hit.dest_start:hit.dest_end])


_NOT = re.compile(r"\b(?:not|no|never|cannot|without|\w+n't|не|нет|нельзя|без)\b")
_STOP = set("the a an of to in on is are be and or for you your it its with at by as this that from will can if have has we our i please и в на с по для это вы ваш или".split())
RETELL = 0.6                 # share of the quote's meaningful words found in one place of a source: 0.6 and more for a retelling, about 0.3 for inventions


def _stems(text):
    return {w if w[0].isdigit() else w[:5] for w in re.findall(r"\d+(?:[.,]\d+)*|[^\W\d_]+", _norm(text)) if w not in _STOP}


def places(sources):
    """Sources cut into places for retold: a line with the two lines above it (an article title often names the subject)."""
    lines = [l.strip() for l in (sources or "").split("\n") if l.strip()]
    return [(line, _stems(line), _stems(" ".join(lines[max(0, i - 2):i + 1]))) for i, line in enumerate(lines)]


def retold(quote, spots):
    """The source line the quote retells in almost the same words, or an empty string. All numbers must match.
    The code does not guarantee the meaning of a retelling, so the operator sees the line itself next to it."""
    want = _stems(quote)
    if len(want) < 3:
        return ""
    numbers, hits = {w for w in want if w[0].isdigit()}, []
    for line, own, around in spots:
        if numbers <= own and len(want & own) >= 2:
            share = len(want & around) / len(want)
            if share >= RETELL:
                hits.append((share, len(want & own), line))
    hits.sort(reverse=True)
    # negation is compared with the closest sentence of the line: otherwise "available" and "not available" look alike
    for share, _, line in hits[:5]:
        near = max(re.split(r"(?<=[.!?;])\s+", line), key=lambda x: len(want & _stems(x)))
        if share >= hits[0][0] - 0.1 and bool(_NOT.search(_norm(quote))) == bool(_NOT.search(_norm(near))):
            return near
    return ""


def _quotes(part):
    """Quotes of one field: the model sometimes joins two with "..." or adds where it took them from (" — from template").
    A question cannot be a quote of a fact: those are the client's words."""
    part = re.sub(r"[\"”»]\s*[—–-]\s.*$|\s+[—–-]\s*from\b.*$", "", part)
    return [q for q in (p.strip("\"“”«» ,;") for p in re.split(r"\s*(?:\.\.\.|…)\s*", part)) if len(q) >= 4 and not q.endswith("?")]


def check(lines, sources, client=""):
    """Block lines -> {"facts": [...], "retold": [{"quote", "source"}], "derived": [{"text", "quotes", "ok"}], "missing": [...], "bad": [...]}.
    retold: a retelling instead of an exact quote, source is the place in the source; bad: quotes that are not in the sources.
    client: the client's message. In a conclusion ("the client has 6 devices") its words are fine as a condition, but they are not a source of facts."""
    corpus, said, spots = _norm(sources), _norm(client), None
    out = {"facts": [], "retold": [], "derived": [], "missing": [], "bad": []}
    for line in lines[:12]:
        kind, body = _LINE.match(line).groups()
        parts = [p.strip() for p in body.split("|")]
        if kind == "N":
            out["missing"].append(parts[0].strip("\"“”«» ")[:200])
            continue
        lost = False
        quotes = [q for p in (parts if kind == "F" else parts[1:]) for q in _quotes(p)]
        for q in list(quotes):
            if found(q, corpus):
                if kind == "F":
                    out["facts"].append(q[:300])
                continue
            if kind == "D" and _norm(q) and _norm(q) in said:
                quotes.remove(q)
                continue
            spots = places(sources) if spots is None else spots
            source = retold(q, spots)
            if source:
                out["retold"].append({"quote": q[:300], "source": source[:300]})
            else:
                lost = True
                if q[:200] not in out["bad"]:
                    out["bad"].append(q[:200])
        if kind == "D" and parts[0]:         # a conclusion without a single quote is shown too: it is a guess, and the operator has to see it
            out["derived"].append({"text": parts[0][:300], "quotes": [q[:300] for q in quotes], "ok": bool(quotes) and not lost})
    return out


def warnings(result):
    """Remarks for the operator: what in the reply does not stand on the sources."""
    out = [tr("Quote not found in the sources: \"{q}\"", q=q) for q in result["bad"]]
    return out + [tr("Conclusion without confirmed grounds: \"{text}\"", text=d["text"]) for d in result["derived"] if not d["ok"] and not d["quotes"]]
