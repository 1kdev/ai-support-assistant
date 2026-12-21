"""Checks rules for contradictions, duplicates, the wrong scope and discrepancies with the knowledge base.

Runs on a button and changes nothing itself: it returns a list of problems, and the operator applies the removal or move
(one by one or all at once). Some checks are free (duplicates, scope), the rest are done by the model.
"""
import json
import re

import config
from rapidfuzz import fuzz

from services import history, llm_client, usage
from services.i18n import tr
from support.langutil import language_name
from support import feedback, prompt_builder, projects

NESTLY_WORDS = re.compile(r"\b(nestly|thermostat|hub|smart plug|bulb|wi-?fi|starter plan|plus plan|automation)\b", re.I)
APP_WORDS = re.compile(r"\b(pebble|stepup|sleepwell|focusflow|premium)\b", re.I)
SCOPE_PROMPT = ("Our support serves two product groups: NESTLY (a smart-home app: thermostats, lights, plugs, Starter and Plus plans) "
                "and APPS (Pebble Labs mobile apps such as StepUp, SleepWell and FocusFlow with a Premium subscription). "
                "For each rule below decide where it applies: "
                "\"nestly\", \"apps\", or \"all\" ONLY if it is about tone, language, format or behaviour that is identical for both groups. "
                "Return ONLY a JSON object {{\"<id>\": \"nestly|apps|all\"}} for every rule.\n\n{rules}")
BASE_FILES = ("role.md", "limits.md", "chat.md", "email.md", "app_nestly.md")

CONFLICT_PROMPT = ("You audit instruction rules for a customer-support chatbot. You get BASE RULES (files) and LEARNED RULES (numbered by id). "
                   "Find: (1) two learned rules that contradict each other; (2) a learned rule that contradicts a base rule; "
                   "(3) learned rules that say the same thing (one is enough). Ignore rules about different groups or modes that cannot apply together. "
                   "Return ONLY a JSON array, each item: {{\"kind\": \"conflict\"|\"duplicate\", \"ids\": [rule ids involved], "
                   "\"remove\": [ids of learned rules to delete to fix it, never a base rule], \"problem\": \"one or two sentences in {language}\"}}. "
                   "Return [] if everything is consistent. Be strict: report real contradictions only.\n\nBASE RULES:\n{base}\n\nLEARNED RULES:\n{learned}")

KB_PROMPT = ("You check support rules against the knowledge base. For each rule below you get passages from the knowledge base. "
             "Report a rule only if a passage clearly contradicts it (different number, plan, step or fact). "
             "Return ONLY a JSON array of {{\"ids\": [rule id], \"remove\": [rule id], \"problem\": \"{language}: what the rule says and what the knowledge base says\"}}. "
             "Return [] if nothing contradicts.\n\n{items}")


def _spend(tokens):
    try:
        before = usage.summary()["cost_usd"]
        total = usage.add(**tokens)
        history.add(tokens, total["cost_usd"] - before, "audit")
    except Exception:
        pass


def _json(text):
    m = re.search(r"\[.*\]", text or "", re.S)
    return json.loads(m.group(0)) if m else []


def _words(text):
    # Latin and Cyrillic letters: rules may be written in either language
    return {w for w in re.findall(r"[a-zа-я0-9$]{5,}", text.lower())}


_kb_cache = {}


def _all_chunks(g):
    """All knowledge-base articles of the group (for the apps: sections of all apps, a rule may concern any of them)."""
    if g not in _kb_cache:
        from support import kb_search
        try:
            _kb_cache[g] = kb_search.split_kb(prompt_builder.read_text(prompt_builder.KB_DIR / projects.GROUPS[g]))
        except Exception:
            _kb_cache[g] = []
    return _kb_cache[g]


def _kb_passages(rule, group):
    groups = [g for g in projects.GROUPS if group in ("all", g)]
    scored = []
    want = _words(rule["text"])
    if not want:
        return ""
    for g in groups:
        for c in _all_chunks(g):
            have = _words(c["text"])
            scored.append((len(want & have) / len(want), c["text"]))
    scored.sort(key=lambda x: -x[0])
    return "\n---\n".join(t[:1300] for sc, t in scored[:2] if sc >= 0.25)


def run():
    rules = feedback.rules()
    issues, seen = [], set()
    by_id = {r["id"]: r for r in rules}

    def add(kind, ids, problem, remove=None, scope=None):
        key = (kind, tuple(sorted(ids)))
        if key in seen or not problem:
            return
        seen.add(key)
        issues.append({"kind": kind, "problem": problem[:400],
                       "rules": [{"id": i, "group": by_id[i]["group"], "mode": by_id[i]["mode"], "text": by_id[i]["text"]} for i in ids if i in by_id],
                       "remove": [i for i in (remove or []) if i in by_id], "scope": scope})

    # 1. duplicates (free)
    for n, a in enumerate(rules):
        for b in rules[n + 1:]:
            if fuzz.token_set_ratio(a["text"].lower(), b["text"].lower()) >= 82 and a["group"] == b["group"] and a["mode"] == b["mode"]:
                add("duplicate", [a["id"], b["id"]], tr("Two rules say the same thing."), remove=[b["id"]])
    # 2. wrong scope (free)
    for r in rules:
        e_hits = {m.lower() for m in NESTLY_WORDS.findall(r["text"])}
        has_e = "nestly" in e_hits or len(e_hits) >= 3          # one or two generic words like Wi-Fi do not make a rule "about Nestly"
        has_r = bool(APP_WORDS.search(r["text"]))
        if r["group"] != "nestly" and has_e and not has_r:
            add("scope", [r["id"]], tr("A rule about Nestly is set as \"{scope}\": it may get into answers about the apps.", scope=_scope(r["group"])), scope="nestly")
        elif r["group"] != "apps" and has_r and not has_e and re.search(r"stepup|sleepwell|focusflow|pebble", r["text"], re.I):
            add("scope", [r["id"]], tr("A rule about the Pebble Labs apps is set as \"{scope}\": it may get into answers about Nestly.", scope=_scope(r["group"])), scope="apps")
    # 2b. "all projects" rules: the model decides whether they actually belong to a single group
    wide = [r for r in rules if r["group"] == "all" and r["id"] not in {i["rules"][0]["id"] for i in issues if i["kind"] == "scope" and i["rules"]}]
    if wide:
        try:
            text, tokens = llm_client.ask([{"role": "user", "content": SCOPE_PROMPT.format(rules="\n".join(f"{r['id']}: {r['text']}" for r in wide)[:20000])}],
                                          max_tokens=1200, temperature=0, fast=True)
            _spend(tokens)
            m = re.search(r"\{.*\}", text, re.S)
            guess = json.loads(m.group(0)) if m else {}
            for r in wide:
                g = str(guess.get(r["id"], "all")).lower()
                if g in ("nestly", "apps"):
                    add("scope", [r["id"]], tr("The rule is set as \"all projects\" but belongs only to the group \"{scope}\".", scope=_scope(g)), scope=g)
        except Exception:
            pass
    # 3. contradictions between rules and with the rule files (model)
    if rules:
        base = ""
        for name in BASE_FILES:
            try:
                base += f"[{name}]\n" + prompt_builder.read_text(config.BASE_DIR / "rules" / name)[:6000] + "\n\n"
            except Exception:
                pass
        learned = "\n".join(f"{r['id']} [{r['group']}:{r['mode']}] {r['text']}" for r in rules)
        text, tokens = llm_client.ask([{"role": "user", "content": CONFLICT_PROMPT.format(base=base[:24000], learned=learned[:20000], language=language_name())}],
                                      max_tokens=1500, temperature=0)
        _spend(tokens)
        try:
            for x in _json(text):
                ids = [str(i) for i in x.get("ids", []) if str(i) in by_id]
                if ids:
                    add("conflict" if x.get("kind") != "duplicate" else "duplicate", ids, str(x.get("problem", "")), remove=[str(i) for i in x.get("remove", [])])
        except (ValueError, AttributeError):
            pass
        # 4. rules versus the knowledge base (model): Nestly and the apps separately, so that both are checked
        for grp in ("nestly", "apps"):
            items = []
            for r in rules:
                if r["group"] in (grp, "all"):
                    psg = _kb_passages(r, grp if r["group"] == "all" else r["group"])
                    if psg:
                        items.append(f"RULE {r['id']}: {r['text']}\nKNOWLEDGE BASE:\n{psg}")
                if len(items) >= 16:
                    break
            if not items:
                continue
            text, tokens = llm_client.ask([{"role": "user", "content": KB_PROMPT.format(items="\n\n=====\n".join(items), language=language_name())}],
                                          max_tokens=1200, temperature=0)
            _spend(tokens)
            try:
                for x in _json(text):
                    ids = [str(i) for i in x.get("ids", []) if str(i) in by_id]
                    if ids:
                        add("kb", ids, str(x.get("problem", "")), remove=[str(i) for i in x.get("remove", ids)])
            except (ValueError, AttributeError):
                pass
    return {"total": len(rules), "issues": issues}


def _scope(group):
    """Display name of a rule group, in the UI language."""
    return {"all": tr("all projects"), "nestly": "Nestly", "apps": tr("apps")}.get(group, group)


def apply(remove, scope):
    """remove: list of rule ids to delete; scope: {id: group} to move. Returns (removed, moved)."""
    removed = moved = 0
    for rid in remove or []:
        if feedback.delete_rule(str(rid)):
            removed += 1
    for rid, group in (scope or {}).items():
        if group not in feedback.GROUPS:
            continue
        with feedback._lock:
            cur = feedback._read_rules()
            for r in cur:
                if r["id"] == str(rid) and r["group"] != group:
                    r["group"] = group
                    moved += 1
            feedback._write_rules(cur)
    return removed, moved
