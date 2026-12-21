"""Training mode: the model plays customers, the app answers as usual, a judge model scores the answers against the rules.

This shows weak spots without your manual checks. Nothing is sent to customers or stored in the window history.
The result of the last run is stored in data/training.json and goes into the export for review.
"""
import json
import os
import random
import uuid
import threading
import re
import time

import config
from services import history, llm_client, usage
from services.i18n import tr, current_lang, use_lang, lang_name
from support import checks, prompt_builder, projects

FILE = config.BASE_DIR / "data" / "training.json"

GEN_PROMPT = ("You write test messages for customer support. Product: {product}\n"
              "Write {n} different messages that REAL clients of this product could send to support. Clients write informally, with typos "
              "and abbreviations, in many languages (match the mix of languages in the real examples; if there are none use English, Spanish, "
              "Portuguese, Indonesian, Hindi in Latin letters, Arabic, Turkish). Length from 3 words to 3 sentences. "
              "Every message must be about THIS product only, never about another product or app.\n\n"
              "REAL client messages for this product (copy their style, topics and level of detail, do not copy them word for word):\n{real}\n\n"
              "Topics covered by this product's knowledge base:\n{topics}\n{focus}\n"
              "Return ONLY a JSON array of {n} strings, no comments.")

JUDGE_PROMPT = ("You are a strict QA reviewer of a customer-support assistant. The assistant answers clients of ONE product: {product}\n\n"
                "COMPANY RULES:\n{rules}\n\nKNOWLEDGE BASE AND TEMPLATES the assistant had for this question:\n{sources}\n\n"
                "Score the reply from 1 to 10. Caps: names another app or product than {project} (or the wrong company) -> max 4; not in the client's language "
                "or mixed languages -> max 3; facts, buttons, links or numbers that are not in the knowledge base or templates -> max 4; ignores what the client "
                "actually asked -> max 4; client has a problem but there is no empathy referring to it -> max 6; makes promises or breaks a company rule -> max 3; "
                "markdown, greeting in chat, wrong length -> max 7. A reply that is correct, empathetic, specific and follows the rules gets 9-10.\n"
                "Return ONLY JSON: {{\"score\": 1-10, \"why\": \"2-3 sentences: what is good and what is wrong\", \"issues\": [\"short problem\", ...], "
                "\"fix\": \"one sentence: which rule to add or change\"}}. Write why, issues and fix in {lang}.")


def _spend(tokens):
    try:
        before = usage.summary()["cost_usd"]
        total = usage.add(**tokens)
        history.add(tokens, total["cost_usd"] - before, "training")
    except Exception:
        pass


def _json(text):
    m = re.search(r"[\[{].*[\]}]", text or "", re.S)
    if not m:
        raise ValueError(tr("no JSON"))
    return json.loads(m.group(0))


def _log_questions(project):
    """Real customer questions for the project: the question log, chat windows, rated answers. Newest first, without repeats."""
    out, seen = [], set()

    def add(q):
        q = " ".join(str(q or "").split("//")[0].split())[:240]       # "//" is an operator mark, not the customer's words
        if len(q) >= 6 and q.lower() not in seen:
            seen.add(q.lower()); out.append(q)

    try:
        for x in sorted(json.loads((config.BASE_DIR / "data" / "questions_log.json").read_text(encoding="utf-8")).get("items", []), key=lambda i: i.get("time", ""), reverse=True):
            if x.get("project") == project:
                add(x.get("question"))
    except Exception:
        pass
    try:
        from support import chat_log
        for _, _, e in chat_log.iter_entries():
            if e.get("project") == project:
                add(e.get("question"))
    except Exception:
        pass
    try:
        for x in json.loads((config.BASE_DIR / "data" / "feedback.json").read_text(encoding="utf-8")).get("items", []):
            if x.get("project") == project:
                add(x.get("question"))
    except Exception:
        pass
    return out


def real_questions(project, k=12):
    """Up to k real questions for the project; if there are few, questions of other projects of the same group are added."""
    own = _log_questions(project)
    if len(own) >= 6:
        return own[:k], len(own)
    group = projects.group_of(project)
    extra = []
    for other, (g, _) in projects.PROJECTS.items():
        if g == group and other != project:
            extra += _log_questions(other)[:6]
    return (own + extra)[:k], len(own)


def project_info():
    """For the interface choice: projects with group, platform and the number of real questions."""
    out = []
    for name, (group, platform) in projects.PROJECTS.items():
        out.append({"name": name, "group": group, "platform": platform, "real": len(_log_questions(name))})
    return out


def _product(project):
    group, platform = projects.PROJECTS[project]
    if group == "nestly":
        return ("Nestly: a smart-home app that controls thermostats, lights and plugs over Wi-Fi, with a free Starter plan "
                "and a paid Plus plan (history, automations, more devices) bought through Google Play or the App Store.")
    return (f"{project}: a Pebble Labs mobile app (Pebble Labs makes simple wellness apps). Clients ask about sign-in, "
            "syncing, notifications, the Premium subscription, data export and bugs.")


def _topics(project):
    try:
        chunks = prompt_builder.kb_chunks(projects.group_of(project), project)
    except Exception:
        return "- sign-in, syncing, notifications, subscription"
    titles = []
    for c in chunks:
        titles += [h.strip("# ").strip()[:70] for h in re.findall(r"(?m)^#{2,4} .+$", c["text"])[:12]]
    random.shuffle(titles)
    return "\n".join("- " + t for t in titles[:25]) or "- sign-in, syncing, notifications, subscription"


def _rules():
    text = ""
    for name in ("role.md", "chat.md", "limits.md"):
        try:
            text += (config.BASE_DIR / "rules" / name).read_text(encoding="utf-8")[:4500] + "\n\n"
        except Exception:
            pass
    try:
        text += "OPERATOR RULES:\n" + prompt_builder.learned_rules("all", "chat")[:3000]
    except Exception:
        pass
    return text.strip()


def _sources(messages):
    """What the app saw from the knowledge base and templates (for the judge, so that it can check the facts)."""
    system = messages[0]["content"]
    kb = system.split("# KNOWLEDGE BASE", 1)[1] if "# KNOWLEDGE BASE" in system else ""
    tpl = ""
    if "# APPROVED RESPONSE TEMPLATES" in kb:
        kb, tpl = kb.split("# APPROVED RESPONSE TEMPLATES", 1)
    return (kb[:7000] + "\n\nTEMPLATES:\n" + tpl[:3000]).strip() or "(nothing found)"


# ---------- training sessions (chats) ----------
CHATS = config.BASE_DIR / "data" / "training_chats.json"
MAX_CHATS = 40
COMPRESS_AFTER = 16          # this many active entries in a chat, after that the old ones are folded into a summary
KEEP_RECENT = 6              # how many latest entries stay expanded after compression

SUMMARY_PROMPT = ("You compress a support-assistant training session into a short memo for the next rounds. Keep: which topics and projects were "
                  "already tested, typical mistakes of the assistant with scores, and EVERY operator correction word for word. Drop greetings and "
                  "repetition. Write in {lang}, up to 12 bullet points.")

_lock = threading.RLock()
_jobs = {}                   # chat_id -> {"step", "error"}


def _load_chats():
    try:
        data = json.loads(CHATS.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("chats"), list):
            return data
    except Exception:
        pass
    data = {"chats": []}
    old = last()                                  # the previous run of the old version becomes the first chat
    if old and old.get("cases"):
        data["chats"].append({"id": "old" + uuid.uuid4().hex[:6], "title": tr("Run {made}", made=str(old.get("made", ""))),
                              "projects": old.get("projects") or [], "created": int(time.time()), "updated": int(time.time()),
                              "summary": "", "corrections": [], "archived": [],
                              "items": [dict(c, kind="case", id=uuid.uuid4().hex[:8]) for c in old["cases"]]})
    return data


def _save_chats(data):
    tmp = str(CHATS) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)
    os.replace(tmp, CHATS)


def _find(data, chat_id):
    return next((c for c in data["chats"] if c["id"] == chat_id), None)


def _avg(items):
    sc = [x["score"] for x in items if x.get("kind") == "case" and x.get("score")]
    return round(sum(sc) / len(sc), 1) if sc else 0


def list_chats():
    with _lock:
        data = _load_chats()
    out = []
    for c in sorted(data["chats"], key=lambda c: -c["updated"]):
        allc = c["archived"] + c["items"]
        out.append({"id": c["id"], "title": c["title"], "projects": c["projects"], "updated": c["updated"],
                    "count": sum(1 for x in allc if x.get("kind") == "case"), "average": _avg(allc),
                    "running": c["id"] in _jobs})
    return out


def get_chat(chat_id):
    with _lock:
        c = _find(_load_chats(), chat_id)
        if not c:
            return None
        c = json.loads(json.dumps(c))
        job = _jobs.get(chat_id)
    allc = c["archived"] + c["items"]
    c["average"] = _avg(allc)
    per = {}
    for x in allc:
        if x.get("kind") == "case" and x.get("score"):
            per.setdefault(x["project"], []).append(x["score"])
    c["per_project"] = {k: round(sum(v) / len(v), 1) for k, v in per.items()}
    c["running"] = bool(job)
    c["step"] = job["step"] if job else ""
    c["error"] = c.pop("last_error", "")
    return c


def new_chat(chosen):
    names = [p for p in (chosen or []) if p in projects.PROJECTS][:8] or ["Nestly"]
    now = int(time.time())
    chat = {"id": uuid.uuid4().hex[:10], "title": ", ".join(names[:3]) + (f" +{len(names) - 3}" if len(names) > 3 else "") + " · " + time.strftime("%d.%m %H:%M"),
            "projects": names, "created": now, "updated": now, "summary": "", "corrections": [], "archived": [], "items": []}
    with _lock:
        data = _load_chats()
        data["chats"].append(chat)
        data["chats"] = sorted(data["chats"], key=lambda c: -c["updated"])[:MAX_CHATS]
        _save_chats(data)
    return chat["id"]


def delete_chat(chat_id):
    with _lock:
        if chat_id in _jobs:
            raise ValueError(tr("Training is running in this chat, wait for it to finish."))
        data = _load_chats()
        n = len(data["chats"])
        data["chats"] = [c for c in data["chats"] if c["id"] != chat_id]
        _save_chats(data)
        return len(data["chats"]) != n


def clear_chats():
    with _lock:
        if _jobs:
            raise ValueError(tr("Training is running, wait for it to finish."))
        _save_chats({"chats": []})


def _update(chat_id, fn):
    with _lock:
        data = _load_chats()
        c = _find(data, chat_id)
        if c:
            fn(c)
            c["updated"] = int(time.time())
            _save_chats(data)
        return c


def _step(chat_id, text):
    with _lock:
        if chat_id in _jobs:
            _jobs[chat_id]["step"] = text


def start_job(chat_id, kind, **kw):
    """kind: next (the model comes up with n questions), ask (you write the question), correct (your correction of the last answer)."""
    with _lock:
        if not _find(_load_chats(), chat_id):
            raise ValueError(tr("There is no such chat."))
        if chat_id in _jobs:
            raise ValueError(tr("Training is already running in this chat."))
        _jobs[chat_id] = {"step": tr("Starting…")}
    lang = current_lang()          # the background thread has no request: pin the operator's UI language for it

    def run():
        with use_lang(lang):
            _job(chat_id, kind, kw)
    threading.Thread(target=run, daemon=True).start()


def _ask(*a, **k):
    text, tokens = llm_client.ask(*a, **k)
    _spend(tokens)
    return text


def _notes(chat):
    out = ""
    if chat.get("summary"):
        out += "Summary of earlier rounds of this training:\n" + chat["summary"][:2500] + "\n"
    if chat.get("corrections"):
        out += "OPERATOR CORRECTIONS from this training (they override your habits):\n" + "\n".join("- " + x for x in chat["corrections"][-20:])
    return out.strip()


def _case(chat, project, question, source):
    """The AI answers the question, the judge scores it. Returns a record for the chat."""
    group = projects.group_of(project)
    case = {"kind": "case", "id": uuid.uuid4().hex[:8], "project": project, "group": group, "question": question,
            "source": source, "t": int(time.time())}
    notes = _notes(chat)
    try:
        lang = prompt_builder.guess_language(question)[0]
        msgs, _, _ = prompt_builder.build_messages("chat", group, project, question, language=lang)
        if chat.get("corrections"):
            msgs[0] = dict(msgs[0], content=msgs[0]["content"] + "\n\n# OPERATOR CORRECTIONS (follow them)\n" + "\n".join("- " + x for x in chat["corrections"][-20:]))
        _step(chat["id"], tr("The AI is answering: {project}", project=project))
        answer = _ask(msgs, max_tokens=prompt_builder.answer_tokens("chat"))
        answer, _ = prompt_builder.ensure_language(answer, lang)
        answer = checks.clean_app_names(answer, project, group)
        case["answer"] = answer.strip()
        _step(chat["id"], tr("The judge is evaluating the answer…"))
        rules = _rules() + ("\n\n" + notes if notes else "")
        verdict = _json(_ask([{"role": "system", "content": JUDGE_PROMPT.format(lang=lang_name(), product=_product(project), project=project, rules=rules, sources=_sources(msgs))},
                              {"role": "user", "content": f"Client message:\n{question}\n\nAssistant reply:\n{answer}"}],
                             temperature=0, max_tokens=500))
        case["score"] = max(1, min(10, int(verdict.get("score", 0) or 0)))
        case["why"] = str(verdict.get("why") or "")[:500]
        case["issues"] = [str(x)[:200] for x in (verdict.get("issues") or [])][:5]
        case["fix"] = str(verdict.get("fix") or "")[:300]
    except (ValueError, TypeError, llm_client.LLMError) as e:
        case["error"] = str(e)[:150]
    if case.get("score") and case["score"] <= 8:
        _step(chat["id"], tr("Extracting a rule from the remarks…"))
        case["rule"] = propose_rule(case, "; ".join(case.get("issues") or []) + (" | " + case["fix"] if case.get("fix") else ""))
    return case


def _job(chat_id, kind, kw):
    try:
        chat = get_chat(chat_id)
        if kind == "next":
            n = max(1, min(int(kw.get("n") or 1), 5))
            focus = str(kw.get("focus") or "").strip()[:300]
            done_q = [x["question"] for x in chat["archived"] + chat["items"] if x.get("kind") == "case"][-30:]
            for project in chat["projects"]:
                _step(chat_id, tr("Coming up with questions: {project}", project=project))
                real, _ = real_questions(project)
                prompt = GEN_PROMPT.format(product=_product(project), n=n, topics=_topics(project),
                                           real="\n".join("- " + q for q in real) or "(none yet)",
                                           focus=("The operator wants to test this situation, make most messages about it: " + focus + "\n") if focus else "")
                if done_q:
                    prompt += "\nAlready asked in this session, do not repeat these topics:\n" + "\n".join("- " + q[:120] for q in done_q)
                if chat.get("summary"):
                    prompt += "\nSession memo:\n" + chat["summary"][:1500]
                try:
                    qs = [str(q).strip() for q in _json(_ask([{"role": "user", "content": prompt}], temperature=0.9, max_tokens=900, fast=True)) if str(q).strip()][:n]
                except (ValueError, llm_client.LLMError) as e:
                    note = {"kind": "note", "id": uuid.uuid4().hex[:8], "text": tr("Could not come up with questions for {project}: {err}", project=project, err=str(e)[:120]), "t": int(time.time())}
                    _update(chat_id, lambda c: c["items"].append(note))
                    continue
                for q in qs:
                    case = _case(chat, project, q, "model")
                    _update(chat_id, lambda c: c["items"].append(case))
                    done_q.append(q)
        elif kind == "ask":
            project = kw.get("project") if kw.get("project") in chat["projects"] else chat["projects"][0]
            case = _case(chat, project, kw["text"], "operator")
            _update(chat_id, lambda c: c["items"].append(case))
        elif kind == "correct":
            text = kw["text"]
            last_case = next((x for x in reversed(chat["items"]) if x.get("kind") == "case"), None)
            note = {"kind": "note", "id": uuid.uuid4().hex[:8], "text": text, "t": int(time.time()), "correction": True}

            def add_note(c):
                c["items"].append(note)
                c["corrections"] = (c.get("corrections") or []) + [text]
            _update(chat_id, add_note)
            if last_case:
                chat = get_chat(chat_id)
                case = _case(chat, last_case["project"], last_case["question"], "retry")
                case["retry_of"] = last_case["id"]
                _update(chat_id, lambda c: c["items"].append(case))
        chat = get_chat(chat_id)
        if len(chat["items"]) > COMPRESS_AFTER:
            compress(chat_id)
    except Exception as e:                      # any error is visible in the chat instead of getting lost in the console
        msg = str(e)[:200]
        _update(chat_id, lambda c: c.update(last_error=msg))
    finally:
        with _lock:
            _jobs.pop(chat_id, None)
        try:
            c = get_chat(chat_id)
            if c:
                FILE.write_text(json.dumps({"made": time.strftime("%Y-%m-%d %H:%M"), "projects": c["projects"], "average": c["average"],
                                            "per_project": c["per_project"], "cases": [x for x in c["archived"] + c["items"] if x.get("kind") == "case"][-40:]},
                                           ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            pass


def compress(chat_id):
    """Old chat entries are folded into a summary (the operator's corrections are kept verbatim separately). Returns the number folded."""
    chat = get_chat(chat_id)
    if not chat:
        raise ValueError(tr("There is no such chat."))
    old = chat["items"][:-KEEP_RECENT] if len(chat["items"]) > KEEP_RECENT else []
    if not old:
        return 0
    lines = []
    for x in old:
        if x.get("kind") == "case":
            lines.append(f"[{x.get('project')}] client: {x.get('question','')[:300]}\nassistant: {x.get('answer','')[:500]}\njudge {x.get('score','?')}/10: {x.get('why','')[:300]}")
        else:
            lines.append(("OPERATOR CORRECTION: " if x.get("correction") else "note: ") + x.get("text", "")[:400])
    prev = ("Previous memo:\n" + chat["summary"] + "\n\n") if chat.get("summary") else ""
    summary = _ask([{"role": "system", "content": SUMMARY_PROMPT.format(lang=lang_name())},
                    {"role": "user", "content": prev + "Session log:\n" + "\n\n".join(lines)[:14000]}], temperature=0.2, max_tokens=700, fast=True).strip()
    if not summary:
        raise ValueError(tr("The model returned an empty summary."))
    ids = {x["id"] for x in old}

    def apply(c):
        c["archived"] += [x for x in c["items"] if x["id"] in ids]
        c["items"] = [x for x in c["items"] if x["id"] not in ids]
        c["summary"] = summary[:3000]
    _update(chat_id, apply)
    return len(old)


def find_case(chat_id, case_id):
    c = get_chat(chat_id)
    if not c:
        return None
    return next((x for x in c["archived"] + c["items"] if x.get("id") == case_id and x.get("kind") == "case"), None)


def propose_rule(case, comment):
    """Turns a remark into a rule for the model (like the "Rate the answer" button) but saves nothing.
    Returns {"group","mode","text"} or {"none": reason}."""
    from support import feedback
    item = {"mode": "chat", "group": projects.group_of(case["project"]), "project": case["project"],
            "question": case["question"], "answer": case.get("answer", ""), "score": case.get("score") or 5, "comment": comment[:900]}
    try:
        verdict, tokens = feedback._analyze(item)
        _spend(tokens)
    except Exception as e:
        return {"none": tr("failed: {err}", err=str(e)[:80])}
    if verdict[0] == "rule":
        group, mode, text = projects.group_of(case["project"]), verdict[2], verdict[3]   # a training rule belongs only to the project's group (apps or nestly), not to all
        if feedback._is_duplicate(text, group, mode):
            return {"none": tr("such a rule already exists")}
        return {"group": group, "mode": mode, "text": text}
    if verdict[0] == "duplicate":
        return {"none": tr("such a rule already exists")}
    return {"none": verdict[1] if len(verdict) > 1 else tr("the remark is too specific")}


def last():
    try:
        return json.loads(FILE.read_text(encoding="utf-8"))
    except Exception:
        return None
