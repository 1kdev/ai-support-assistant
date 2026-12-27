"""Local support operator assistant. Run: python app.py"""
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor

from werkzeug.exceptions import HTTPException
from flask import Flask, Response, jsonify, render_template, request, send_file, stream_with_context

import config                                                        # settings (project root)
from bot import telegram_bot                                         # Telegram bot
from services import updater, backup, balance, events, history, jobs, llm_client, models, openrouter_stats, settings, usage   # model, tokens, settings, backups, balance
from study import assistant                                                       # the "Assistant" section
from services import attribution
from services.i18n import tr
from support import cache, chat_log, kb_search, chat_meta, checks, edits, feedback, grounds, projects, prompt_builder, report, rewrite, stale, textsub, ticket, topic   # customer answers

updater.apply_seed()   # first update set-up from data/update_seed.json (if it exists)
settings.load()   # settings from the UI on top of config.py
app = Flask(__name__)
try:
    import argon2, cryptography, pyotp, segno                           # noqa: F401  sign-in libraries
    from auth import web as auth_web                                    # sign-in: password + 2FA, sessions, permissions (see auth/)
except ImportError as _missing:
    if os.environ.get("AICHAT_HEALED"):
        raise SystemExit(f"Parts of the program are missing ({_missing}). Install the libraries: python -m pip install -r requirements.txt")
    # The version was installed by the old installer: it did not know the auth/ and static/ folders and did not install libraries.
    # The new installer is already on disk: we fetch the same release and the libraries, then restart.
    print(f"Parts of the new version are missing ({_missing}). Downloading them from the repository...", flush=True)
    _plan = updater.inspect_remote()
    if _plan.get("files"):
        updater.apply(_plan.get("token"))
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", os.path.join(os.path.dirname(os.path.abspath(__file__)), "requirements.txt")], check=False)
    print("Done, restarting the site...", flush=True)
    os.environ["AICHAT_HEALED"] = "1"
    os.execv(sys.executable, [sys.executable] + sys.argv)
auth_web.install(app)


@app.before_request
def _projects_fresh():
    projects.refresh()                     # projects.json was edited by hand: new projects are visible without a restart

app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
MAX_IMAGES = 4


def clean_images(raw):
    """Only data:image/..., at most MAX_IMAGES of them and ~8 MB each."""
    out = []
    for item in (raw if isinstance(raw, list) else [])[:MAX_IMAGES]:
        if isinstance(item, str) and item.startswith("data:image/") and len(item) < 8_000_000:
            out.append(item)
    return out

MODES = ("chat", "email")
_BG = ThreadPoolExecutor(max_workers=6, thread_name_prefix="bg")     # short background requests (ticket topic etc.)



def error(message, status=400):
    return jsonify({"error": message}), status


def _reply_id(reply):
    entry_id = reply.get("entry_id") if isinstance(reply, dict) else None
    return entry_id if isinstance(entry_id, str) and len(entry_id) <= 64 else ""


def _log(mode, data, project, question, answer, source, images=0, stats=None, topic_name="", tone="", summary=""):
    """Writes to the local window history. Only if the UI sent a window number (chat).
    stats: tokens and answer time, shown in the history. A history error never breaks the answer itself."""
    if not data.get("chat"):
        return None
    try:
        reply = data.get("reply_to")
        chat_id, entry_id = chat_log.add(mode, data["chat"], project,
                                         question or (tr("(screenshot without text)") if images else ""),
                                         answer, source, images, topic_name, tone,
                                         reply=str(reply.get("answer") or "").strip() if isinstance(reply, dict) else "",
                                         reply_id=_reply_id(reply), summary=summary)
        if stats:
            chat_meta.set_stats(entry_id, stats)
        # "Ask the model" after an answer from the cache: the previous entry is replaced by the new one, it is no longer in the window
        old = data.get("replace_entry")
        if isinstance(old, str) and old and len(old) <= 64:
            chat_meta.hide(old)
        return {"mode": mode, "chat": chat_id, "entry": entry_id}
    except Exception as e:
        app.logger.warning("History not saved: %s", e)
        return None


@app.get("/")
def index():
    a = auth_web.current()
    from services import version as _v
    if not attribution.ok():                                            # the author attribution is mandatory (LICENSE, section 2)
        return attribution.page(), 503
    return render_template("index.html", csrf=a["csrf"], me=a["username"], role=a["role"], ver=auth_web.static_ver(getattr(_v, "VERSION", "1")),
                           author=attribution.LABEL, author_url=attribution.URL)


@app.get("/api/status")
def api_status():
    """Everything the UI needs on load."""
    return jsonify({
        "projects": [{"name": n, "group": projects.group_of(n)} for n in projects.PROJECTS],
        "groups": list(projects.GROUPS),
        "model": config.MODEL,
        "empty_files": prompt_builder.empty_files(),
        "api_ready": bool(config.API_KEY),
        "usage": usage.summary(),
    })


def _topic_result(future):
    """Topic and tone from the background request: ({"topic", "tone"}, tokens). Not in time or an error: empty, the answer neither waits nor fails because of it."""
    if future is None:
        return {"topic": "", "tone": ""}, None
    try:
        return future.result(timeout=4)      # the topic is not important enough to hold a ready answer any longer
    except Exception:
        return {"topic": "", "tone": ""}, None


def _spend(tokens, model):
    """The spending of a service request goes into the shared counter and the chart."""
    before = usage.summary()["cost_usd"]
    total = usage.add(**tokens)
    history.add(tokens, total["cost_usd"] - before, model)
    return total


class ApiError(Exception):
    """An error with text for the operator and a response code."""
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _full_parts(parts, main, verify, total):
    """Input breakdown that adds up to the total: parts of the main request are rescaled from "characters / 4" to its real size,
    the draft check and the other requests (goal, language, topic, search, retries) are shown separately."""
    rough = sum(n for _, n in parts)
    if not rough or not main:
        return parts
    out = [[name, round(n * main / rough)] for name, n in parts]
    rest = total - main - verify
    return out + ([[tr("Draft check"), verify]] if verify else []) + ([[tr("Service requests and retries"), rest]] if rest > 0 else [])


def _why_verify(messages, answer, note, kind, approved=""):
    """Does the model need to check the draft: the reason or an empty string. An ordinary reply is compared
    with the sources by code, and the model is called when there is something to doubt."""
    if getattr(config, "VERIFY_ALWAYS", False):
        return tr("on for every reply")
    if note:
        return tr("operator note")
    if kind in ("loss", "complaint"):
        return tr("loss or complaint")
    lost = _suspects(messages, answer, approved)
    return tr("not in the sources: {list}", list=", ".join(lost[:3])) if lost else ""


def _suspects(messages, answer, approved=""):
    """Facts of the answer (numbers, links, names) that are in none of the sources sent to the model."""
    texts = []
    for m in messages:
        c = m["content"]
        texts.append(c if isinstance(c, str) else "\n".join(p.get("text", "") for p in c))
    # earlier bad replies do not count as a source
    seen = re.sub(r"OPERATOR FEEDBACK ON SIMILAR QUESTIONS:.*?(?=\n\nProject: )", "", "\n".join(texts), flags=re.S)
    return checks.unsupported_facts(answer, seen, approved)


def _model_stream(messages, mode, session, stream, clock=None, web=False, think=False, items=0, notes=None):
    """One request to the main model. A generator: yields ("delta", text), at the end returns (text, tokens).
    notes: a list that receives the lines of the hidden grounds block (None: the block was not requested).

    The first characters are held back until it is clear that the model did not answer UNKNOWN_MARK: such an answer
    is not shown to the operator, the request is repeated with the whole knowledge base instead."""
    clock = clock if clock is not None else {}
    clock.setdefault("start", time.perf_counter())
    mark, held, state = config.UNKNOWN_MARK, "", None      # state: None = not clear yet, True = UNKNOWN_MARK, False = a normal answer
    end = None
    screen = grounds.Stream()                              # the grounds block never reaches the screen
    room = prompt_builder.answer_tokens(mode, items) + (grounds.TOKENS if notes is not None else 0)
    model = (getattr(config, "THINK_MODEL", "") or None) if think else None      # "Thinking": the answer can be given to a stronger model
    for ev in llm_client.ask_stream(messages, model=model, max_tokens=room, session=session, stream=stream, web=web, think=think):
        if ev[0] == "delta" and notes is not None:
            ev = ("delta", screen.feed(ev[1]))
            if not ev[1]:
                continue
        if ev[0] == "reset":                                   # the fallback model started writing the answer
            held, state, screen = "", None, grounds.Stream()
            yield ("reset",)
        elif ev[0] == "end":
            end = ev
            clock["end"] = time.perf_counter()
        elif state is False:
            clock.setdefault("first", time.perf_counter())
            yield ev
        elif state is None:
            held += ev[1]
            if len(held.lstrip()) >= len(mark):
                state = held.lstrip().startswith(mark)
                if not state:
                    clock.setdefault("first", time.perf_counter())
                    yield ("delta", held)
    text = end[1]
    if notes is not None:
        text, notes[:] = grounds.split(text)
    if state is None and not text.lstrip().startswith(mark):
        yield ("delta", text)                                  # a very short answer, as a whole (or the grounds block was not closed)
    return text, end[2], end[3]


_SHOT_WORDS = re.compile(r"screenshot|скриншот|скрин|captura|capture d|ekran görüntü|tangkapan layar|لقطة", re.I)


def _answer_events(data, stream=True):
    """The answer to a client question as a stream of events (so the answer can be shown as it is written):
    ("delta", text) while the model writes, ("reset",) if the answer had to start over, ("result", dict) at the end.
    Any error: ApiError."""
    t0 = time.perf_counter()
    mode = data.get("mode")
    project = data.get("project")
    question = (data.get("question") or "").strip()
    raw_question = question   # as typed by the operator, for the history
    # The operator appends a comment (often in Russian) after the client's message: it is an instruction for the model, not the client's language or text
    question, note = prompt_builder.split_operator_note(question)
    images = clean_images(data.get("images"))
    web = bool(data.get("web"))              # the "Web search" checkbox
    think = bool(data.get("think"))          # the "Thinking" button
    if not question and not images:
        raise ApiError(tr("Paste the client's question."))
    if not question:
        question = "The client sent a screenshot without text."
    if mode not in MODES:
        raise ApiError(tr("Unknown mode."))
    if project not in projects.PROJECTS:
        raise ApiError(tr("Unknown project. Check support/projects.py."))
    group = projects.group_of(project)
    # The ticket topic (service model) is computed in parallel with everything else; with a screenshot it waits for its description

    # A quote opens its own branch. The latest window answers are needed only for a regular send.
    history_pairs, skip_titles = [], set()
    parent_summary = ""          # stored branch summary up to the selected answer (cumulative, see chat_log.branch_summary)
    raw_reply = data.get("reply_to")
    entry_id = _reply_id(raw_reply)
    explicit_reply = isinstance(raw_reply, dict) and bool(entry_id or str(raw_reply.get("answer") or "").strip())
    reply_to = None
    if explicit_reply:
        reply_to = {"answer": str(raw_reply.get("answer") or "").strip()[:2000],
                    "question": prompt_builder.split_operator_note(str(raw_reply.get("question") or ""))[0][:800]}
    if data.get("chat"):
        try:
            skip = chat_meta.hidden_ids()
            old = data.get("replace_entry")
            if isinstance(old, str) and old:
                skip.add(old)
            if explicit_reply:
                branch = chat_log.reply_branch(mode, data["chat"], entry_id, skip)
                if branch:
                    selected = branch[-1]
                    parent_summary = chat_log.branch_summary(selected)
                    reply_to = {"question": prompt_builder.split_operator_note(selected.get("question", ""))[0][:800],
                                "answer": selected["answer"][:2000]}
                history_pairs = [(prompt_builder.split_operator_note(e.get("question", ""))[0][:600], e["answer"][:850])
                                 for e in branch[:-1]]
                source_ids = [e["id"] for e in branch[-3:]]
            else:
                history_pairs = [(prompt_builder.split_operator_note(q)[0], a)
                                 for q, a in chat_log.context(mode, data["chat"], None, skip)]
                source_ids = chat_log.recent_ids(mode, data["chat"], 3, skip) if history_pairs else []
            if source_ids and getattr(config, "REPEAT_GUARD", True):
                skip_titles = chat_meta.used_sources(source_ids)
        except Exception as e:
            app.logger.warning("Dialogue context not read: %s", e)

    # Topic and tone: a very short message ("Bacot lu", "yes", "why?") is assessed together with the client's previous question
    topic_text = question
    if len(question) < 40 and (history_pairs or reply_to):
        before = reply_to["question"] if reply_to and reply_to["question"] else (history_pairs[-1][0] if history_pairs else "")
        if before:
            topic_text = before[:600] + "\n\nClient's latest message: " + question
    f_topic = _BG.submit(topic.detect_full, topic_text, "") if not images else None

    # 1. First the cache of approved answers.
    if not data.get("skip_cache") and not images and not note and not history_pairs and not reply_to and not web:   # the cache is not used when there is an operator comment
        hit = cache.find_similar(question, group, mode, project)
        # A different third-party service in the question: the cached answer does not fit, go to the model.
        if hit and textsub.services_in(question) != textsub.services_in(hit[0]["question"]):
            hit = None
        if hit and _SHOT_WORDS.search(hit[0]["answer"]):        # the cached answer thanks for a screenshot but there is none
            hit = None
        if hit:
            entry, score = hit
            cached_answer = entry["answer"]          # an answer of a twin already has the names and links of this project
            info, topic_tokens = _topic_result(f_topic)
            topic_name = info["topic"]
            if topic_tokens:
                _spend(topic_tokens, llm_client.fast_model())
            seconds = round(time.perf_counter() - t0, 1)
            yield ("result", {
                "source": "cache",
                "topic": topic_name,
                "tone": info["tone"],
                "sources": [{"kind": "cache", "title": entry["question"][:120], "score": score}],
                "project_hint": projects.guess(question, project),
                "tokens": topic_tokens,
                "answer": cached_answer,
                "cached_question": entry["question"],
                "cache_id": "" if entry.get("foreign") else entry["id"],      # an edited twin answer is saved as a new entry of this project
                "score": score,
                "unknown": False,
                "seconds": seconds,
                "log": _log(mode, data, project, raw_question, cached_answer, "cache", len(images),
                            stats={"seconds": seconds}, topic_name=topic_name, tone=info["tone"]),
            })
            return

    # 2. Not in the cache: a request to the model.
    if usage.summary()["limit_reached"]:
        raise ApiError(tr("Token limit reached (TOKEN_LIMIT in config.py). Model requests are stopped, the cache keeps working."), 429)
    client_text = question                  # the language is detected from the client's text, not from the screenshot description
    n_items = checks.count_items(client_text)
    prev = (reply_to["question"], reply_to["answer"]) if reply_to else (history_pairs[-1] if history_pairs else ("", ""))
    lang_src = (prev[0] + "\n" + client_text) if prev[0] else client_text
    shots, shot_tokens = "", None
    ctx, extra_tokens, f_web = {"web": web, "images": images or None}, [], None   # the main model sees the images itself, not just a description    # the client's goal and what was found on the web: into every prompt assembly
    # Three independent jobs run at the same time: language detection (sometimes a service model request),
    # reading the screenshot and the knowledge base search (an embeddings request). They used to run one after another.
    def _timed(fn, *args):
        t = time.perf_counter()
        out = fn(*args)
        return out, round(time.perf_counter() - t, 1)
    non_latin = sum(ch.isalpha() and ord(ch) > 0x24F for ch in client_text) > 0.3 * max(1, sum(ch.isalpha() for ch in client_text))
    # Goal and message type (service model, in parallel with the language): always in chat, the type decides how to open the answer
    need_goal = mode in ("chat", "email") or (reply_to and len(client_text) < 120) or (history_pairs and len(client_text) < 60) or web or non_latin
    with ThreadPoolExecutor(max_workers=4) as pool:
        f_lang = pool.submit(_timed, prompt_builder.detect_language, lang_src)
        f_goal = pool.submit(llm_client.client_goal, prev[0], prev[1], client_text, note, project,
                             history=history_pairs if reply_to else (), summarize_branch=bool(reply_to),
                             prev_summary=parent_summary) if need_goal else None
        if images:
            f_shots = pool.submit(llm_client.describe_images, images, question)
            try:
                shots, shot_tokens = f_shots.result()
            except llm_client.LLMError as e:
                raise ApiError(str(e), 502)
            f_topic = _BG.submit(topic.detect_full, client_text, shots)
            question = f"{question}\n\nScreenshot content (rough transcription by a helper model, for search only; the image itself is attached, rely on the image):\n{shots}"   # the search covers the screenshot text too
        # Client goal (service model): a short reply to our message ("iPhone") or a web search.
        # The goal ("how to allow notifications on iPhone") is used to pick articles and saved answers, and for the web search as well.
        web_query = ""
        if f_goal is not None:
            try:
                goal, web_query, goal_tokens, kind, branch_summary, note_full = f_goal.result()
                ctx["kind"] = kind
                ctx["goal"] = goal
                ctx["branch_summary"] = branch_summary
                ctx["lean"] = bool(note) and note_full and not web      # the note itself is the answer: no knowledge base needed
                extra_tokens.append(goal_tokens)
            except Exception as e:
                app.logger.warning("Client goal not determined: %s", e)
            if web:
                f_web = pool.submit(llm_client.web_facts, ctx.get("goal") or question, web_query or ctx.get("goal") or question)
        search_text = prompt_builder.search_query(question, history_pairs, reply_to=reply_to, goal=ctx.get("goal", ""))
        f_rank = pool.submit(_timed, prompt_builder.rank_knowledge, group, project, search_text)
        (lang, lang_tokens), t_lang = f_lang.result()
        ranked, t_search = f_rank.result()
        if f_web is not None:
            try:
                facts, web_tokens = f_web.result()
                ctx["web_facts"] = facts
                extra_tokens.append(web_tokens)
            except Exception as e:
                app.logger.warning("Web search failed: %s", e)
    ctx["with_grounds"] = bool(getattr(config, "GROUNDS", True)) and mode in ("chat", "email") and not note
    notes = [] if ctx["with_grounds"] else None
    messages, search, used = prompt_builder.build_messages(mode, group, project, question, language=lang, note=note,
                                                           history=history_pairs, ranked=ranked or False, reply_to=reply_to, skip_titles=skip_titles, **ctx)
    sources = (messages[0].get("meta") or {}).get("sources", [])
    prompt_parts = (messages[0].get("meta") or {}).get("parts", [])      # where the answer came from: articles, templates, saved answers
    used_model = config.MODEL
    session = f"support-{group}-{mode}"      # requests of one kind go to one provider: the request cache is not lost
    clock = {}
    t_prep = time.perf_counter() - t0                  # everything before the model request: language, screenshot, knowledge base search
    try:
        answer, tokens, used_model = yield from _model_stream(messages, mode, session, stream, clock, think=think, items=n_items, notes=notes)
        main_input = tokens["prompt_tokens"]
        for extra in extra_tokens:                     # service requests (client goal, web search) are part of the answer cost
            tokens = {k: tokens[k] + (extra or {}).get(k, 0) for k in tokens}
        # The search may have missed the needed article. Then we ask once with a three times larger selection of articles (no closeness cut-off).
        # Previously the whole base went in this case: about 34 thousand tokens and +5-8 seconds, and the answer did not get better from a heap of articles.
        if (search or ctx.get("lean")) and config.KB_FULL_RETRY and config.UNKNOWN_MARK in answer:
            yield ("reset",)
            ctx["lean"] = False
            messages, _, used = prompt_builder.build_messages(mode, group, project, question, language=lang, note=note,
                                                              history=history_pairs, ranked=ranked or False, wide=True, reply_to=reply_to, skip_titles=skip_titles, **ctx)
            sources = (messages[0].get("meta") or {}).get("sources", [])
            prompt_parts = (messages[0].get("meta") or {}).get("parts", [])
            answer, again, used_model = yield from _model_stream(messages, mode, session, stream, think=think, items=n_items, notes=notes)
            tokens = {name: tokens[name] + again[name] for name in tokens}
            main_input = again["prompt_tokens"]
        # the client keeps writing and the answer repeats the earlier advice in other words: we ask once for a new one, based on the current message
        if (history_pairs or reply_to) and config.UNKNOWN_MARK not in answer and getattr(config, "REPEAT_GUARD", True):
            prior = [a for _, a in history_pairs[-4:]] + ([reply_to["answer"]] if reply_to else [])
            if checks.repeat_share(answer, prior) >= 0.25:
                avoid = [x for a in prior[-3:] for x in checks._sentences(a)][:12]
                yield ("reset",)
                messages, _, used = prompt_builder.build_messages(mode, group, project, question, language=lang, note=note,
                                                                  history=history_pairs, ranked=ranked or False, reply_to=reply_to, avoid=avoid, skip_titles=skip_titles, **ctx)
                answer, again, used_model = yield from _model_stream(messages, mode, session, stream, think=think, items=n_items, notes=notes)
                tokens = {name: tokens[name] + again[name] for name in tokens}
                main_input = again["prompt_tokens"]
        # Guard: the main model checks the answer and only flags remarks for the operator. The shown answer is not rewritten: rewriting spoiled good answers.
        verdict, verify_input, verify_why = [], 0, ""
        # the quotes are checked against the request the model answered last
        base = grounds.check(notes, (messages[0].get("meta") or {}).get("corpus", ""), client_text) if notes else None
        if mode in ("chat", "email") and getattr(config, "VERIFY_ANSWERS", True) and config.UNKNOWN_MARK not in answer:
            verify_why = _why_verify(messages, answer, note, ctx.get("kind", ""), prompt_builder.approved_text(group, project))
        if verify_why:
            try:
                sys_msg = messages[0]
                kb_part = sys_msg["content"][sys_msg.get("cache_split", 0):] if isinstance(sys_msg.get("content"), str) else ""
                seen = sys_msg.get("meta") or {}
                guide = seen.get("guide", "")                           # the whole guide is in the constant part, the guard has to be given it separately; selected sections are already in kb_part
                if guide:
                    kb_part = "APP GUIDE (verified in the app):\n" + guide + "\n\n" + kb_part
                limits = prompt_builder.for_group(prompt_builder.read_text(prompt_builder.RULES_DIR / "limits.md"), group)
                mode_rules = prompt_builder.for_group(prompt_builder.read_text(prompt_builder.RULES_DIR / f"{mode}.md"), group)
                rules_fixed = "\n".join(r for r in (seen.get("rules") or ()) if r)       # the check gets only excerpts close to the draft
                if limits:                                              # without the operator's restrictions and templates the guard calls a template an invention
                    rules_fixed += "\n\nRESTRICTIONS (operator-approved rules and ready templates; their wording, links, timeframes and steps are SUPPORTED, never report them):\n" + limits
                if mode_rules:
                    rules_fixed += "\n\nRESPONSE RULES (operator rules for this reply: contacts, links, phrasing; supported):\n" + mode_rules
                verdict, v_tokens = llm_client.verify_answer(
                    answer, client_text, note, kb_part, rules_fixed, ctx.get("kind", ""), bool(images), lang,
                    template=prompt_builder.read_text(prompt_builder.RULES_DIR / f"email_{group}.md") if mode == "email" else "",
                    suspects=() if note else _suspects(messages, answer, prompt_builder.approved_text(group, project)))
                tokens = {k: tokens[k] + v_tokens[k] for k in tokens}
                verify_input = v_tokens["prompt_tokens"]
            except llm_client.LLMError as e:
                app.logger.warning("Answer check failed: %s", e)
        if base and config.UNKNOWN_MARK not in answer:
            verdict = list(verdict or []) + grounds.warnings(base)
        # the chat length is outside the operator's range: we ask for one rewrite (models often write longer than asked)
        fit = ""            # what the length fitting did: "" not needed, rewritten, rejected (the rewrite did not fit), error
        if mode == "chat" and getattr(config, "LENGTH_REWRITE", True) and config.UNKNOWN_MARK not in answer:
            low, high = checks.chat_range()
            size = len(answer.strip())
            floor = 0 if note else low         # a reply by an operator note may be short: do not pad it
            if size > high or size < floor:      # any deviation from the operator's range: up to two rewrite attempts, then a hard trim
                for attempt in range(2):
                    size = len(answer.strip())
                    if floor <= size <= high:
                        break
                    try:
                        fixed_text, fix_len = llm_client.ask(
                            [{"role": "system", "content": "You edit support chat replies. Return ONLY the edited reply, in the same language, "
                                                           "same facts, steps, links and tone, no comments. Keep any empathy sentence and any thank-you for the client's idea. KEEP THE FORMATTING EXACTLY: the same paragraphs separated by "
                                                           "blank lines, numbered steps and list items each on their own line. Never merge paragraphs or steps into one block."},
                             {"role": "user", "content": f"Rewrite this reply so that it is between {low} and {high} characters including spaces, "
                                                         f"aim for about {int((low + high) / 2) if size > high else low + 40} (now {size}). "
                                                         + ("It is TOO LONG: remove the least important details and sentences, keep every essential step and link."
                                                            if size > high else "It is too short: add the missing important detail from the reply's own facts, without inventing anything.")
                                                         + f"\n\nReply:\n{answer}"}],
                            max_tokens=prompt_builder.answer_tokens(mode), temperature=0)
                        tokens = {k: tokens[k] + fix_len[k] for k in tokens}
                        new = fixed_text.strip()
                        keeps_layout = new.count("\n") >= min(answer.count("\n"), 2) and new.count("\n\n") >= min(answer.count("\n\n"), 1)
                        if new and keeps_layout and abs(len(new) - (low + high) / 2) < abs(size - (low + high) / 2):
                            answer = new          # we take it if it is closer to the range than before
                            fit = "rewritten"
                        else:
                            fit = "rejected_layout" if new else "rejected_size"
                    except llm_client.LLMError:
                        fit = "error"
                        break
                if len(answer.strip()) > high:     # the model did not fit: we cut the tail by paragraphs, then by sentences
                    answer = checks.trim_to(answer, high)
                    fit = "trimmed"
        # safeguard: the client did not write in English but the answer came out in English: we translate
        answer, fix_tokens = prompt_builder.ensure_language(answer, lang)
        answer = checks.strip_meta(answer)                       # without phrases like "The operator's note doesn't give..."
        answer = textsub.fix_platform(answer, project)          # only the selected app's service
        if mode == "email" and config.UNKNOWN_MARK not in answer:
            answer = checks.strip_hedge(answer)                          # without "I don't have a verified..." in email
            answer = checks.strip_handoff(answer)                        # without "we passed it to the developers"
            lost = checks.missing_items(answer, n_items) if n_items >= 2 else []
            if lost:                                                     # the client sent a list and some questions got no answer: ask once to complete it
                try:
                    full, more = llm_client.ask(
                        messages + [{"role": "assistant", "content": answer},
                                    {"role": "user", "content": f"Your email has no answer for question number(s) {', '.join(map(str, lost))} of the client's {n_items}. "
                                                                f"Return the FULL email again with all {n_items} numbered answers in order: keep every existing answer and the template parts exactly as they are, "
                                                                f"add a short concrete answer for the missing number(s) using only the knowledge base, never leave a bare number."}],
                        max_tokens=prompt_builder.answer_tokens(mode, n_items), temperature=0, session=session)
                    full = checks.strip_handoff(checks.strip_hedge(grounds.split(full)[0].strip()))
                    if full and config.UNKNOWN_MARK not in full and len(checks.missing_items(full, n_items)) < len(lost):
                        answer = full
                    fix_tokens = {k: (fix_tokens or {}).get(k, 0) + more.get(k, 0) for k in more}
                except llm_client.LLMError as e:
                    app.logger.warning("Could not complete the numbered answers: %s", e)
            answer, tpl_tokens = prompt_builder.ensure_email_template(answer, project, group, lang, question)   # the email follows the template: greeting, introduction, link, closing
            if tpl_tokens:
                fix_tokens = {k: (fix_tokens or {}).get(k, 0) + tpl_tokens.get(k, 0) for k in tpl_tokens}
            answer = checks.clean_email(answer, project, group)      # strictly by the template: no signature, with the app name
            answer = checks.localize_email(answer, lang)                # the greeting and the name Alex in the client's language
        elif mode == "chat":
            answer = checks.clean_app_names(answer, project, group)    # the chat names the selected app, not another one
            answer = checks.strip_dev_site(answer, question)             # pebblelabs.example only when the client asks
            answer = checks.strip_tail_question(answer)                  # without the stock "Which option suits you better?" at the end
            answer = checks.strip_hedge(answer)                          # without "I cannot confirm from the sources"
            answer = checks.strip_handoff(answer)                        # without "we passed it to the developers"
            answer = checks.strip_greeting(answer)                       # without "Hi there." at the start: the operator has already greeted
        # the chat widget window accepts at most 1000 characters: only in this case is the answer shortened (all points and links stay)
        CHAT_HARD_LIMIT = 1000
        if mode == "chat" and len(answer) > CHAT_HARD_LIMIT and config.UNKNOWN_MARK not in answer:
            for target in (900, 750, 650):
                try:
                    short, cut = llm_client.ask(
                        [{"role": "system", "content": "You shorten a support chat reply. Return ONLY the reply, same language. Keep every question answered, every numbered point, every step, "
                                                       "every link exactly as written, the opening thank-you or empathy sentence and the line breaks. Only make sentences much more compact: drop filler, never drop a point."},
                         {"role": "user", "content": f"The reply is {len(answer)} characters. Make it at most {target} characters, that is about {target // 6} words in total.\n\n{answer}"}],
                        max_tokens=prompt_builder.answer_tokens(mode), temperature=0)
                except llm_client.LLMError:
                    break
                tokens = {k: tokens[k] + cut[k] for k in tokens}
                if short.strip() and len(short.strip()) < len(answer):
                    answer = short.strip()
                if len(answer) <= CHAT_HARD_LIMIT:
                    break
            answer = checks.fit_points(answer, CHAT_HARD_LIMIT)      # safeguard: points and links stay
        if fix_tokens:
            tokens = {k: tokens[k] + fix_tokens[k] for k in tokens}
    except llm_client.LLMError as e:
        raise ApiError(str(e), 502)
    if shot_tokens:
        tokens = {k: tokens[k] + shot_tokens[k] for k in tokens}
    if lang_tokens:
        tokens = {k: tokens[k] + lang_tokens[k] for k in tokens}
    info, topic_tokens = _topic_result(f_topic)                 # by this time the service model has already answered
    topic_name = info["topic"]
    if topic_tokens:
        tokens = {k: tokens[k] + topic_tokens[k] for k in tokens}
    if search:   # the cost of the search itself (embeddings) also goes into the counter
        tokens["prompt_tokens"] += search["prompt_tokens"]
        tokens["cost"] += search["cost"]

    prompt_parts = _full_parts(prompt_parts, main_input, verify_input, tokens["prompt_tokens"])
    before = usage.summary()["cost_usd"]
    total = usage.add(**tokens)
    history.add(tokens, total["cost_usd"] - before, config.MODEL)   # history for the cost chart
    seconds = round(time.perf_counter() - t0, 1)
    t_end = clock.get("end", time.perf_counter())
    timing = {"prep": round(t_prep, 1), "lang": t_lang, "search": t_search,
              "first": round(clock["first"] - clock["start"], 1) if "first" in clock else None,      # how long the model thought before the first word
              "model": round(t_end - clock["start"], 1) if "start" in clock else None,
              "after": round(time.perf_counter() - t0 - (t_end - t0), 1)}                           # length, language, topic after the model's answer

    if note and config.UNKNOWN_MARK not in answer and getattr(config, "LEARN_FROM_NOTES", True) and not data.get("_test"):
        _BG.submit(feedback.learn_from_note, project, client_text, note, answer)    # a general fact from the note becomes a rule
    if base and base["missing"] and not data.get("_test"):
        try:
            report.add_missing(mode, project, client_text, base["missing"])
        except OSError as e:
            app.logger.warning("Knowledge-base gap not recorded: %s", e)
    yield ("result", {
        "source": "model",
        "grounds": base,                                   # facts with quotes, conclusions and gaps; None: there was no block
        "timing": timing,
        "answer": answer,
        "unknown": config.UNKNOWN_MARK in answer,
        "verify": verdict,
        "verify_why": verify_why,                          # why the model checked the draft; empty: comparison by code was enough
        "think": think,
        "kind": ctx.get("kind", ""),
        "topic": topic_name,
        "tone": info["tone"],
        "sources": sources,
        "project_hint": projects.guess(client_text, project),
        "log": _log(mode, data, project, raw_question,
                    "" if config.UNKNOWN_MARK in answer else answer,
                    "unknown" if config.UNKNOWN_MARK in answer else "model", len(images),
                    stats={"tokens": tokens, "seconds": seconds, "timing": timing, "sources": sources[:14]}, topic_name=topic_name, tone=info["tone"],
                    summary=ctx.get("branch_summary") or ""),
        "tokens": tokens,
        "usage": total,
        "screenshot_text": shots,
        "client_question": client_text if note else "",   # without the operator's comment (for saving to the cache)
        "seconds": seconds,
        "used_saved": used,
        "context_used": len(history_pairs),
        "model": used_model,
        "fallback": used_model != config.MODEL,            # the main one did not answer, the fallback did
        "provider": llm_client.served(used_model),         # who answered: Anthropic, Alibaba...
        "language": lang,
        "fit": fit,
        "search_fallback": (search or {}).get("fallback", ""),
        "prompt_parts": prompt_parts,
    })


@app.post("/api/answer")
def api_answer():
    """The whole answer as one JSON (also used by the Telegram bot)."""
    data = request.get_json(silent=True) or {}
    result = None
    try:
        for event in _answer_events(data, stream=False):
            if event[0] == "result":
                result = event[1]
    except ApiError as e:
        return error(str(e), e.status)
    return jsonify(result)


@app.post("/api/answer/stream")
def api_answer_stream():
    """The same answer as a stream: JSON lines one after another. The first words are visible while the model is still writing.
    Events: delta (a piece of text), reset (start showing again), result (the outcome), error."""
    data = request.get_json(silent=True) or {}

    def line(obj):
        return json.dumps(obj, ensure_ascii=False) + "\n"

    def generate():
        try:
            for event in _answer_events(data, stream=bool(config.STREAM)):
                if event[0] == "delta":
                    yield line({"event": "delta", "text": event[1]})
                elif event[0] == "reset":
                    yield line({"event": "reset"})
                else:
                    yield line({"event": "result", "result": event[1]})
        except ApiError as e:
            yield line({"event": "error", "error": str(e), "status": e.status})
        except Exception as e:
            app.logger.exception(e)
            yield line({"event": "error", "error": tr("Internal server error (code {code}).", code=_log_unexpected(e)), "status": 500})

    return Response(stream_with_context(generate()), mimetype="application/x-ndjson",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------- Checking and editing a finished answer ----------

@app.post("/api/answer/check")
def api_answer_check():
    """Local check of the answer against your rules. Spends no tokens."""
    data = request.get_json(silent=True) or {}
    mode = data.get("mode") if data.get("mode") in MODES else "chat"
    return jsonify(checks.check_answer(str(data.get("answer") or ""), mode, str(data.get("language") or "")))


@app.post("/api/answer/sent")
def api_answer_sent():
    """The answer was copied: the difference between the model's draft and what went to the client is remembered (no tokens spent)."""
    data = request.get_json(silent=True) or {}
    if data.get("project") not in projects.PROJECTS:
        return error(tr("Unknown project."))
    return jsonify(edits.record(data.get("mode") if data.get("mode") in MODES else "chat", data["project"], str(data.get("question") or ""),
                                str(data.get("original") or ""), str(data.get("final") or ""), entry=str(data.get("entry") or ""),
                                chat=str(data.get("chat") or ""), topic=str(data.get("topic") or "")))


@app.get("/api/edits")
def api_edits():
    return jsonify({"stats": edits.stats(), "items": edits.items(25)})


@app.post("/api/edits/analyze")
def api_edits_analyze():
    """The service model looks for repeated habits in your edits and suggests rules."""
    if usage.summary()["limit_reached"]:
        return error(tr("Token limit reached. Model requests are stopped."), 429)
    try:
        result, tokens = edits.analyze()
    except llm_client.LLMError as e:
        return error(str(e), 502)
    if tokens:
        result["usage"] = _spend(tokens, llm_client.fast_model())
    return jsonify(result)


@app.post("/api/prefetch")
def api_prefetch():
    """The operator pasted a question but has not sent it yet: we compute the question vector in advance for the knowledge base and answer cache search.
    These are exactly the texts the answer will use later, so it starts faster. Responds at once, the work runs in the background."""
    data = request.get_json(silent=True) or {}
    mode = data.get("mode") if data.get("mode") in MODES else "chat"
    question, _ = prompt_builder.split_operator_note((data.get("question") or "").strip()[:4000])
    if len(question) < 6 or not config.KB_SEARCH or not config.API_KEY:
        return jsonify({"ok": False})
    texts = [question]
    if data.get("chat"):
        try:
            pairs = [(prompt_builder.split_operator_note(q)[0], a) for q, a in chat_log.context(mode, data["chat"], None, chat_meta.hidden_ids())]
            if pairs:
                texts.append(prompt_builder.search_query(question, pairs))
        except Exception:
            pass
    _BG.submit(kb_search.prefetch, texts)
    return jsonify({"ok": True})


@app.post("/api/project/guess")
def api_project_guess():
    """Hint: which project the client's question resembles (by app and platform names, locally)."""
    data = request.get_json(silent=True) or {}
    return jsonify({"hint": projects.guess(str(data.get("text") or ""), str(data.get("current") or ""))})


# ---------- quality check: regression and comparison with FACT rules ----------
def _quality_answer(case):
    """An answer to a test case the normal way: no cache, no window history, no learning from the note."""
    from support import quality
    data = {"mode": "chat", "project": case["project"], "question": case["question"], "skip_cache": True, "_test": True}
    img = quality.image_url(case.get("image", ""))
    if img:
        data["images"] = [img]
    r = None
    for ev in _answer_events(data, stream=False):
        if ev[0] == "result":
            r = ev[1]
    r = r or {}
    return r.get("answer", ""), {"verify": r.get("verify"), "seconds": r.get("seconds")}


@app.get("/api/admin/quality")
def api_quality():
    from support import quality
    return jsonify(quality.status())


@app.post("/api/admin/quality/run")
def api_quality_run():
    from support import quality
    return jsonify({"started": quality.start_run(_quality_answer)})


@app.post("/api/admin/quality/reconcile")
def api_quality_reconcile():
    from support import quality
    return jsonify({"started": quality.start_reconcile()})


@app.post("/api/admin/quality/cases")
def api_quality_add():
    from support import quality
    d = request.get_json(silent=True) or {}
    try:
        return jsonify(quality.add_case(str(d.get("project") or ""), str(d.get("question") or ""),
                                        [str(x) for x in d.get("expect") or []], [str(x) for x in d.get("forbid") or []]))
    except ValueError as e:
        return error(str(e))


@app.delete("/api/admin/quality/cases/<case_id>")
def api_quality_delete(case_id):
    from support import quality
    return jsonify({"deleted": quality.delete_case(case_id)})


@app.post("/api/admin/quality/kb/<item_id>/apply")
def api_quality_kb_apply(item_id):
    from support import quality
    try:
        item = quality.apply_kb_fix(item_id)
    except ValueError as e:
        return error(str(e))
    _BG.submit(prompt_builder.warm_index)
    _BG.submit(stale.scan)
    return jsonify({"ok": True, "file": item["file"]})


@app.post("/api/admin/quality/dismiss")
def api_quality_dismiss():
    from support import quality
    d = request.get_json(silent=True) or {}
    quality.dismiss(str(d.get("kind") or ""), str(d.get("id") or ""))
    return jsonify({"ok": True})


@app.get("/api/stale")
def api_stale():
    flags, scanned = stale.open_flags()
    return jsonify({"flags": flags, "scanned": scanned, "threshold": config.STALE_THRESHOLD})


@app.post("/api/stale/scan")
def api_stale_scan():
    try:
        return jsonify(stale.scan(rebaseline=bool((request.get_json(silent=True) or {}).get("rebaseline"))))
    except Exception as e:
        return error(tr("Check failed (code {code}).", code=_log_unexpected(e)), 502)


@app.post("/api/stale/<flag_id>/dismiss")
def api_stale_dismiss(flag_id):
    if not stale.dismiss(flag_id):
        return error(tr("This flag is already closed or was not found. Refresh the list."), 404)
    return jsonify({"done": True})


@app.post("/api/stale/<flag_id>/check")
def api_stale_check(flag_id):
    """Deep check of a single answer by the service model (only on your button press)."""
    if usage.summary()["limit_reached"]:
        return error(tr("Token limit reached. Model requests are stopped."), 429)
    try:
        result, tokens = stale.deep_check(flag_id)
    except ValueError as e:
        return error(str(e), 404)
    except llm_client.LLMError as e:
        return error(str(e), 502)
    result["usage"] = _spend(tokens, llm_client.fast_model())
    return jsonify(result)


@app.post("/api/answer/rewrite")
def api_answer_rewrite():
    """"Shorter", "Softer", "More detailed", "Translate for me": the service model edits a ready answer."""
    data = request.get_json(silent=True) or {}
    if usage.summary()["limit_reached"]:
        return error(tr("Token limit reached. Model requests are stopped."), 429)
    try:
        text, tokens = rewrite.run(data.get("action"), data.get("answer"), data.get("mode") if data.get("mode") in MODES else "chat")
    except ValueError as e:
        return error(str(e))
    except llm_client.LLMError as e:
        return error(str(e), 502)
    total = _spend(tokens, llm_client.fast_model())
    return jsonify({"text": text, "tokens": tokens, "usage": total, "model": llm_client.fast_model()})


@app.post("/api/answer/fix")
def api_answer_fix():
    """"Correct": the operator writes a correction and the main model rewrites the answer. Optionally the correction becomes a rule."""
    data = request.get_json(silent=True) or {}
    if usage.summary()["limit_reached"]:
        return error(tr("Token limit reached. Model requests are stopped."), 429)
    mode = data.get("mode") if data.get("mode") in MODES else "chat"
    project = data.get("project") if data.get("project") in projects.PROJECTS else ""
    question = prompt_builder.split_operator_note(str(data.get("question") or ""))[0]
    try:
        text, tokens = rewrite.fix(str(data.get("answer") or ""), str(data.get("correction") or ""), mode, project,
                                   question, str(data.get("language") or "")[:40])
    except ValueError as e:
        return error(str(e))
    except llm_client.LLMError as e:
        return error(str(e), 502)
    if mode == "email" and project:
        text = checks.clean_email(text, project, projects.group_of(project))
    total = _spend(tokens, config.MODEL)
    out = {"text": text, "tokens": tokens, "usage": total}
    if data.get("rule"):
        group = projects.group_of(project) if project else "all"
        try:
            rule, rtok = feedback.add_manual_rule(str(data.get("correction") or ""), group, mode)
            out["rule"] = rule
            if rtok:
                out["usage"] = _spend(rtok, llm_client.fast_model())
        except (ValueError, llm_client.LLMError) as e:
            out["rule_error"] = str(e)
    return jsonify(out)


# ---------- Answer rating and learned rules ----------

@app.post("/api/feedback")
def api_feedback_add():
    data = request.get_json(silent=True) or {}
    if data.get("project") not in projects.PROJECTS:
        return error(tr("Unknown project."))
    try:
        item, tokens = feedback.submit(
            data.get("mode") if data.get("mode") in MODES else "chat", data["project"], str(data.get("question") or ""),
            str(data.get("answer") or ""), data.get("score"), str(data.get("comment") or ""), entry=str(data.get("entry") or ""),
            chat=str(data.get("chat") or ""), topic=str(data.get("topic") or ""), model=str(data.get("model") or config.MODEL),
            reasons=[str(r) for r in data.get("reasons") or [] if isinstance(r, str)][:7])
    except (ValueError, TypeError) as e:
        return error(str(e) if isinstance(e, ValueError) else tr("The rating is from 1 to 10."))
    out = {"item": item}
    if tokens:
        out["usage"] = _spend(tokens, llm_client.fast_model())
    return jsonify(out)


@app.get("/api/feedback")
def api_feedback_list():
    days = request.args.get("days", 30, type=int)
    return jsonify({"stats": feedback.stats(days), "items": feedback.items(40), "rules": feedback.rules(), "auto": bool(config.FEEDBACK_AUTO_RULES)})


@app.post("/api/feedback/<item_id>/example")
def api_feedback_example(item_id):
    """A rating of 8+ is used as a style sample; here it can be excluded or restored."""
    on = bool((request.get_json(silent=True) or {}).get("on"))
    try:
        return jsonify({"example": feedback.set_example(item_id, on)})
    except ValueError as e:
        return error(str(e), 404)


@app.post("/api/feedback/rule")
def api_feedback_rule_add():
    """A rule by hand: from a remark the site considered too specific, or just like that."""
    data = request.get_json(silent=True) or {}
    try:
        rule, tokens = feedback.add_manual_rule(str(data.get("text") or ""), data.get("group") or "all", data.get("mode") or "all",
                                                data.get("item") if isinstance(data.get("item"), str) and data.get("item") else None)
    except ValueError as e:
        return error(str(e))
    except llm_client.LLMError as e:
        return error(str(e), 502)
    out = {"rule": rule}
    if tokens:
        out["usage"] = _spend(tokens, llm_client.fast_model())
    return jsonify(out)


@app.put("/api/feedback/rule/<rule_id>")
def api_feedback_rule_edit(rule_id):
    try:
        ok = feedback.edit_rule(rule_id, (request.get_json(silent=True) or {}).get("text"))
    except ValueError as e:
        return error(str(e))
    return jsonify({"saved": ok}) if ok else error(tr("Rule not found."), 404)


@app.delete("/api/feedback/rule/<rule_id>")
def api_feedback_rule_delete(rule_id):
    return jsonify({"deleted": feedback.delete_rule(rule_id)})


@app.post("/api/feedback/<item_id>/approve")
def api_feedback_approve(item_id):
    try:
        return jsonify({"item": feedback.approve(item_id, (request.get_json(silent=True) or {}).get("text"))})
    except ValueError as e:
        return error(str(e))


@app.post("/api/feedback/<item_id>/reject")
def api_feedback_reject(item_id):
    try:
        return jsonify({"item": feedback.reject(item_id)})
    except ValueError as e:
        return error(str(e))


# ---------- Report, quality check ----------

@app.get("/api/report")
def api_report():
    days = request.args.get("days", 30, type=int)
    return jsonify({"topics": report.topics(days), "gaps": report.gaps(days), "missing": report.missing()})


@app.post("/api/report/missing/<item_id>/close")
def api_report_missing_close(item_id):
    return jsonify({"closed": report.close_missing(item_id)})


@app.post("/api/report/missing/<item_id>/fact")
def api_report_missing_fact(item_id):
    """The operator writes the missing fact once: it becomes a FACT rule and the gap is closed."""
    data = request.get_json(silent=True) or {}
    item = next((i for i in report.missing(500) if i["id"] == item_id), None)
    if not item:
        return error(tr("This gap is already closed. Refresh the list."), 404)
    if usage.summary()["limit_reached"]:
        return error(tr("Token limit reached. Model requests are stopped."), 429)
    try:
        rule, tokens = feedback.add_fact(item["project"], str(data.get("text") or ""), bool(data.get("whole_group")))
    except ValueError as e:
        return error(str(e))
    report.close_missing(item_id)
    out = {"rule": rule}
    if tokens:
        out["usage"] = _spend(tokens, llm_client.fast_model())
    return jsonify(out)


@app.post("/api/report/resolve")
def api_report_resolve():
    ids = (request.get_json(silent=True) or {}).get("ids")
    return jsonify({"resolved": report.resolve(ids if isinstance(ids, list) else [])})


@app.post("/api/report/backfill")
def api_report_backfill():
    """Assigns topics to old requests (60 per press)."""
    if usage.summary()["limit_reached"]:
        return error(tr("Token limit reached. Model requests are stopped."), 429)
    result = report.backfill(60)
    if result["tokens"]["prompt_tokens"]:
        result["usage"] = _spend(result["tokens"], llm_client.fast_model())
    return jsonify(result)


# ---------- Backups, balance, notifications ----------

@app.get("/api/backups")
def api_backups():
    return jsonify({"backups": backup.list_backups(), "auto": bool(config.BACKUP_AUTO), "keep": config.BACKUP_KEEP})


@app.post("/api/backups")
def api_backup_create():
    made = backup.create("manual")
    return jsonify({"backup": made, "backups": backup.list_backups()})


@app.get("/api/backups/<name>/download")
def api_backup_download(name):
    try:
        return send_file(backup.path_of(name), as_attachment=True, download_name=name)
    except ValueError as e:
        return error(str(e), 404)


@app.post("/api/backups/<name>/restore")
def api_backup_restore(name):
    try:
        result = backup.restore(name)
    except (ValueError, OSError, zipfile.BadZipFile) as e:
        return error(str(e) if isinstance(e, ValueError) else tr("Could not read the backup: {err}", err=e))
    settings.load()                       # settings from the restored settings.json take effect immediately
    return jsonify({**result, "backups": backup.list_backups()})


@app.delete("/api/backups/<name>")
def api_backup_delete(name):
    try:
        backup.delete(name)
    except ValueError as e:
        return error(str(e), 404)
    return jsonify({"backups": backup.list_backups()})


@app.get("/api/cache/export")
def api_cache_export():
    return Response(backup.export_cache(), mimetype="application/json",
                    headers={"Content-Disposition": "attachment; filename=answers-export.json"})


@app.post("/api/cache/import")
def api_cache_import():
    text = (request.get_json(silent=True) or {}).get("text") or ""
    try:
        added, skipped = backup.import_cache(text)
    except ValueError as e:
        return error(str(e))
    return jsonify({"added": added, "skipped": skipped})


@app.get("/api/balance")
def api_balance():
    return jsonify(balance.status(force=request.args.get("force") == "1"))


@app.get("/api/events")
def api_events():
    items, last = events.since(request.args.get("since", 0, type=int))
    return jsonify({"events": items, "last": last})


@app.get("/api/models")
def api_models():
    """OpenRouter models with prices and recommendations for choosing in "Settings"."""
    return jsonify(models.overview(force=request.args.get("force") == "1"))


@app.get("/api/models/providers")
def api_model_providers():
    """Providers of the selected model: prices, request cache, availability. An open selection window polls this address."""
    try:
        return jsonify(models.provider_status(request.args.get("model", "")))
    except models.ModelsError as e:
        return error(str(e), 502)


@app.get("/api/models/health")
def api_model_health():
    """Live availability of the models visible in the list: ?ids=a/b,c/d."""
    return jsonify({"health": models.health((request.args.get("ids") or "")[:4000].split(","))})


@app.post("/api/ticket")
def api_ticket():

    t0 = time.perf_counter()
    data = request.get_json(silent=True) or {}
    raw = (data.get("text") or "").strip()
    images = clean_images(data.get("images"))
    project = data.get("project") if data.get("project") in projects.PROJECTS else ""
    if not raw and not images:
        return error(tr("Paste the text of the request."))
    if usage.summary()["limit_reached"]:
        return error(tr("Token limit reached. Model requests are stopped."), 429)
    shots = ""
    try:
        if images:   # screenshots are first retold as text, as in the "Chat" tab
            shots, shot_tokens = llm_client.describe_images(images, raw)
            raw = (raw or "The client sent a screenshot without text.") + "\n\nScreenshot content (read by a vision model):\n" + shots
        answer, tokens = llm_client.ask(ticket.build_messages(raw, project), max_tokens=400)
        if images:
            tokens = {k: tokens[k] + shot_tokens[k] for k in tokens}
    except llm_client.LLMError as e:
        return error(str(e), 502)
    before = usage.summary()["cost_usd"]
    total = usage.add(**tokens)
    history.add(tokens, total["cost_usd"] - before, config.MODEL)
    title, desc = ticket.parse(answer)
    return jsonify({"title": title, "description": desc, "usage": total,
                    "tokens": tokens, "screenshot_text": shots,
                    "seconds": round(time.perf_counter() - t0, 1)})


# ---------- "Assistant" section ----------

def _count_assistant(tokens):
    before = usage.summary()["cost_usd"]
    total = usage.add(**tokens)
    history.add(tokens, total["cost_usd"] - before, config.ASSISTANT_MODEL or config.MODEL)
    return total


@app.get("/api/assistant")
def api_assistant_view():
    return jsonify(assistant.view(request.args.get("chat")))


@app.post("/api/assistant")
def api_assistant_ask():
    t0 = time.perf_counter()
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    images = clean_images(data.get("images"))
    if not text and not images:
        return error(tr("Write a message or attach a screenshot."))
    if usage.summary()["limit_reached"]:
        return error(tr("Token limit reached. Model requests are stopped."), 429)
    shots, shot_tokens = "", None
    if images:      # the screenshot is first retold as text (once), then stored in the message
        try:
            shots, shot_tokens = llm_client.describe_images(images, text, prompt=llm_client.ASSISTANT_VISION_PROMPT, max_tokens=1000)
        except llm_client.LLMError as e:
            return error(str(e), 502)
    try:
        answer, tokens, view = assistant.ask(text, data.get("chat"), photo=shots, allow_lookup=auth_web.is_admin() and config.ASSISTANT_CODE_LOOKUP)
    except llm_client.LLMError as e:
        if shot_tokens:
            _count_assistant(shot_tokens)
        return error(str(e), 502)
    if shot_tokens:
        keys = set(tokens or {}) | set(shot_tokens)
        tokens = {k: (tokens or {}).get(k, 0) + shot_tokens.get(k, 0) for k in keys}
    total = _count_assistant(tokens) if tokens else usage.summary()
    return jsonify({"answer": answer, "tokens": tokens, "usage": total, "chats": view["chats"], "current": view["current"],
                    "looked": view.get("looked", []), "seconds": round(time.perf_counter() - t0, 1)})


@app.post("/api/assistant/chat")
def api_assistant_chat_new():
    return jsonify(assistant.new_chat())


@app.delete("/api/assistant/chat/<chat_id>")
def api_assistant_chat_delete(chat_id):
    return jsonify(assistant.delete(chat_id))


@app.post("/api/assistant/clear")
def api_assistant_clear():
    return jsonify(assistant.clear((request.get_json(silent=True) or {}).get("chat")))


# ---------- Chat and email windows ----------

@app.get("/api/chatlog/<mode>")
def api_chatlog_view(mode):
    if mode not in MODES:
        return error(tr("Unknown mode."), 404)
    return jsonify(chat_meta.decorate(chat_log.view(mode, request.args.get("chat"))))


@app.post("/api/chatlog/<mode>/chat")
def api_chatlog_new(mode):
    if mode not in MODES:
        return error(tr("Unknown mode."), 404)
    body = request.get_json(silent=True) or {}
    project = body.get("project") if body.get("project") in projects.PROJECTS else ""
    after = body.get("after") if isinstance(body.get("after"), str) else None
    return jsonify(chat_meta.decorate(chat_log.new_chat(mode, project, after)))


@app.delete("/api/chatlog/<mode>/chat/<chat_id>")
def api_chatlog_delete(mode, chat_id):
    if mode not in MODES:
        return error(tr("Unknown mode."), 404)
    return jsonify(chat_meta.decorate(chat_log.delete_chat(mode, chat_id)))


@app.put("/api/chatlog/<mode>/chat/<chat_id>")
def api_chatlog_rename(mode, chat_id):
    if mode not in MODES:
        return error(tr("Unknown mode."), 404)
    body = request.get_json(silent=True) or {}
    if "project" in body:                      # a window remembers its own project; an open window does not change
        if body["project"] not in projects.PROJECTS:
            return error(tr("Unknown project."))
        return jsonify({"saved": chat_log.set_project(mode, chat_id, body["project"])})
    title = str(body.get("title") or "")
    return jsonify(chat_meta.decorate(chat_log.rename_chat(mode, chat_id, title)))


@app.post("/api/chatlog/<mode>/context")
def api_chatlog_context(mode):
    if mode not in MODES:
        return error(tr("Unknown mode."), 404)
    body = request.get_json(silent=True) or {}
    count = body.get("count")
    try:
        count = int(count) if count is not None else None
    except (TypeError, ValueError):
        return error(tr("The number of answers must be a number."))
    try:
        return jsonify(chat_meta.decorate(chat_log.set_context(mode, body.get("chat"), bool(body.get("on")), count)))
    except ValueError as e:
        return error(str(e), 404)


@app.post("/api/chatlog/<mode>/clear")
def api_chatlog_clear(mode):
    if mode not in MODES:
        return error(tr("Unknown mode."), 404)
    chat_id = (request.get_json(silent=True) or {}).get("chat")
    try:
        return jsonify(chat_meta.decorate(chat_log.clear_chat(mode, chat_id)))
    except ValueError as e:
        return error(str(e), 404)


@app.put("/api/chatlog/<mode>/entry/<chat_id>/<entry_id>")
def api_chatlog_entry(mode, chat_id, entry_id):
    """The operator corrected the answer: the sent version stays in the history."""
    if mode not in MODES:
        return error(tr("Unknown mode."), 404)
    answer = ((request.get_json(silent=True) or {}).get("answer") or "").strip()
    if not answer:
        return error(tr("The answer cannot be empty."))
    return jsonify({"updated": chat_log.update_answer(mode, chat_id, entry_id, answer)})


@app.delete("/api/chatlog/<mode>/entry/<chat_id>/<entry_id>")
def api_chatlog_entry_delete(mode, chat_id, entry_id):
    """Delete a message from the window: it also disappears from the dialog context."""
    if mode not in MODES:
        return error(tr("Unknown mode."), 404)
    try:
        return jsonify(chat_meta.decorate(chat_log.delete_entry(mode, chat_id, entry_id)))
    except ValueError as e:
        return error(str(e), 404)


@app.get("/api/cache")
def api_cache_list():
    entries = cache.list_entries(
        group=request.args.get("group") or None,
        mode=request.args.get("mode") or None,
        search=request.args.get("q") or None,
    )
    names = {}
    for name in projects.PROJECTS:
        names.setdefault(projects.group_of(name), []).append(name)
    return jsonify({"entries": [{**e, "project": cache.owner(e)} for e in entries], "projects": names})


@app.post("/api/cache")
def api_cache_add():
    """Saving only on the operator's button."""
    data = request.get_json(silent=True) or {}
    mode = data.get("mode")
    project = data.get("project")
    question = (data.get("question") or "").strip()
    answer = (data.get("answer") or "").strip()
    if mode not in MODES or project not in projects.PROJECTS:
        return error(tr("Unknown mode or project."))
    if not question or not answer:
        return error(tr("Both a question and an answer are required."))
    if config.UNKNOWN_MARK in answer:
        return error(tr("The answer \"{mark}\" cannot be saved. Enter a real answer.", mark=config.UNKNOWN_MARK))
    entry = cache.add(projects.group_of(project), mode, question, answer, project)
    _BG.submit(prompt_builder.warm_index)
    return jsonify({"entry": entry})


@app.post("/api/cache/question")
def api_cache_question():
    """A question from the history without the operator's note: only the client's text may go into the cache."""
    data = request.get_json(silent=True) or {}
    return jsonify({"question": prompt_builder.split_operator_note(str(data.get("question") or ""))[0]})


@app.put("/api/cache/<entry_id>")
def api_cache_update(entry_id):
    data = request.get_json(silent=True) or {}
    entry = cache.update(
        entry_id,
        question=(data.get("question") or "").strip(),
        answer=(data.get("answer") or "").strip(),
        project=data.get("project"),
    )
    if not entry:
        return error(tr("Entry not found."), 404)
    return jsonify({"entry": entry})


@app.delete("/api/cache/<entry_id>")
def api_cache_delete(entry_id):
    return jsonify({"deleted": cache.delete(entry_id)})


@app.post("/api/cache/clear")
def api_cache_clear():
    group = (request.get_json(silent=True) or {}).get("group")
    if group not in projects.GROUPS:
        return error(tr("Choose a group to clear."))
    return jsonify({"deleted": cache.clear_group(group)})


# ---------- Updating the program from an archive ----------

def _local_request():
    """Only the administrator changes updates and program files (role from the server-side session)."""
    return auth_web.is_admin()


@app.get("/api/version")
def api_version():
    return jsonify({"version": updater.state()["version"]})


@app.get("/api/update/state")
def api_update_state():
    return jsonify(updater.state())


@app.post("/api/update/config")
def api_update_config():
    """Repository, branch and GitHub key for updates. The key is stored in .env and is never returned."""
    if not _local_request():
        return error(tr("Updating is available only from the computer where the site is running."), 403)
    body = request.get_json(silent=True) or {}
    repo = str(body.get("repo") or "").strip()
    branch = str(body.get("branch") or "main").strip() or "main"
    if repo and not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        return error(tr("The repository is written as NAME/REPO, for example 1kdev/AI-Support."))
    try:
        fields = {"UPDATE_REPO": repo, "UPDATE_BRANCH": branch}
        if "auto" in body:
            fields["UPDATE_AUTO"] = bool(body.get("auto"))
        settings.save(fields)
        if str(body.get("token") or "").strip():
            updater.save_token(str(body["token"]))
    except ValueError as e:
        return error(str(e))
    return jsonify(updater.state())


@app.post("/api/update/check")
def api_update_check():
    """Is there a version in the repository newer than the installed one."""
    if not _local_request():
        return error(tr("Updating is available only from the computer where the site is running."), 403)
    try:
        return jsonify(updater.check_remote())
    except updater.UpdateError as e:
        return error(str(e))


@app.post("/api/update/inspect")
def api_update_inspect():
    """Archive analysis without installing: list of files and errors. The archive: a file (field file) or a link (url)."""
    if not _local_request():
        return error(tr("Updating is available only from the computer where the site is running."), 403)
    try:
        if "file" in request.files:
            return jsonify(updater.inspect(request.files["file"].read()))
        body = request.get_json(silent=True) or {}
        if body.get("remote"):
            return jsonify(updater.inspect_remote())
        url = str(body.get("url") or getattr(config, "UPDATE_URL", "") or "").strip()
        if not url:
            return error(tr("Choose an update file or give a link."))
        return jsonify(updater.inspect_url(url))
    except updater.UpdateError as e:
        return error(str(e))


@app.post("/api/update/apply")
def api_update_apply():
    """Install a verified update. The site restarts itself in a second."""
    if not _local_request():
        return error(tr("Updating is available only from the computer where the site is running."), 403)
    body = request.get_json(silent=True) or {}
    try:
        result = updater.apply(str(body.get("token") or ""))
    except updater.UpdateError as e:
        return error(str(e))
    except Exception as e:
        return error(tr("Could not install the update (code {code}).", code=_log_unexpected(e)), 500)
    result["restart"] = os.name != "nt" or True
    updater.restart()
    return jsonify(result)


@app.get("/api/review/download")
def api_review_download():
    """File with rules and ratings: download and pass on for review."""
    if not _local_request():
        return error(tr("Available only from the computer where the site is running."), 403)
    from services import review_export
    return Response(review_export.dumps(), mimetype="application/json",
                    headers={"Content-Disposition": "attachment; filename=ai-support-review.json"})


@app.post("/api/review/upload")
def api_review_upload():
    """Send rules and ratings to the review/ folder of the GitHub repository with one press."""
    if not _local_request():
        return error(tr("Available only from the computer where the site is running."), 403)
    from services import review_export
    try:
        return jsonify(review_export.upload())
    except review_export.ReviewError as e:
        return error(str(e))


@app.post("/api/review/apply")
def api_review_apply():
    """Install optimized rules from review/proposed/ of the repository (the old ones are kept in backups/)."""
    if not _local_request():
        return error(tr("Available only from the computer where the site is running."), 403)
    from services import review_export
    try:
        return jsonify(review_export.apply_proposed())
    except review_export.ReviewError as e:
        return error(str(e))


@app.post("/api/rules/audit")
def api_rules_audit():
    """Check the rules for contradictions, duplicates, a wrong scope and mismatches with the knowledge base (changes nothing)."""
    from support import rules_audit
    try:
        return jsonify(rules_audit.run())
    except llm_client.LLMError as e:
        return error(str(e), 502)


@app.post("/api/rules/audit/apply")
def api_rules_audit_apply():
    """Delete the selected rules and/or move them to another group."""
    from support import rules_audit
    data = request.get_json(silent=True) or {}
    removed, moved = rules_audit.apply(data.get("remove") or [], data.get("scope") or {})
    return jsonify({"removed": removed, "moved": moved})


def _training_guard():
    if usage.summary()["limit_reached"]:
        return error(tr("Token limit reached. Model requests are stopped."), 429)
    return None


@app.post("/api/training/propose")
def api_training_propose():
    """Your remark on a training answer: the model rephrases it into a rule (does not save yet)."""
    from study import training
    data = request.get_json(silent=True) or {}
    comment = " ".join(str(data.get("comment") or "").split())[:900]
    case = training.find_case(str(data.get("chat") or ""), str(data.get("case") or ""))
    if not case:
        return error(tr("Could not find that answer."), 404)
    if len(comment) < 5:
        return error(tr("Write a remark."))
    return jsonify(training.propose_rule(case, comment))


@app.post("/api/training/accept")
def api_training_accept():
    """Add the suggested rule to rules/learned.md (applies to all following answers)."""
    import uuid
    from support import feedback
    data = request.get_json(silent=True) or {}
    group, mode = str(data.get("group") or "all"), str(data.get("mode") or "all")
    text = " ".join(str(data.get("text") or "").split())[:400]
    if group not in feedback.GROUPS or mode not in feedback.MODES or len(text) < 12:
        return error(tr("Invalid rule."))
    if feedback._is_duplicate(text, group, mode):
        return jsonify({"ok": True, "duplicate": True})
    feedback.add_rule(group, mode, text, uuid.uuid4().hex[:8])
    return jsonify({"ok": True})


@app.get("/api/training/projects")
def api_training_projects():
    from study import training
    return jsonify({"projects": training.project_info()})


@app.get("/api/training/chats")
def api_training_chats():
    from study import training
    return jsonify({"chats": training.list_chats()})


@app.post("/api/training/chats")
def api_training_chat_new():
    from study import training
    data = request.get_json(silent=True) or {}
    chosen = [str(x) for x in (data.get("projects") or []) if isinstance(x, str)]
    return jsonify({"id": training.new_chat(chosen)})


@app.delete("/api/training/chats")
def api_training_chats_clear():
    from study import training
    try:
        training.clear_chats()
    except ValueError as e:
        return error(str(e), 409)
    return jsonify({"ok": True})


@app.get("/api/training/chats/<chat_id>")
def api_training_chat(chat_id):
    from study import training
    chat = training.get_chat(chat_id)
    return jsonify(chat) if chat else error(tr("There is no such chat."), 404)


@app.delete("/api/training/chats/<chat_id>")
def api_training_chat_delete(chat_id):
    from study import training
    try:
        if not training.delete_chat(chat_id):
            return error(tr("There is no such chat."), 404)
    except ValueError as e:
        return error(str(e), 409)
    return jsonify({"ok": True})


@app.post("/api/training/chats/<chat_id>/<action>")
def api_training_chat_action(chat_id, action):
    """next: the model asks questions; ask: you write the question; correct: your correction of the last answer; compress: compress the history."""
    from study import training
    blocked = _training_guard()
    if blocked:
        return blocked
    data = request.get_json(silent=True) or {}
    text = " ".join(str(data.get("text") or "").split())[:1500]
    try:
        if action == "compress":
            return jsonify({"compressed": training.compress(chat_id)})
        if action == "next":
            training.start_job(chat_id, "next", n=data.get("n", 1), focus=str(data.get("focus") or ""))
        elif action in ("ask", "correct"):
            if len(text) < 2:
                return error(tr("Write a message."))
            training.start_job(chat_id, action, text=text, project=str(data.get("project") or ""))
        else:
            return error(tr("Unknown action."), 404)
    except ValueError as e:
        return error(str(e), 409)
    except llm_client.LLMError as e:
        return error(str(e), 502)
    return jsonify({"ok": True})


@app.post("/api/update/rollback")
def api_update_rollback():
    if not _local_request():
        return error(tr("Updating is available only from the computer where the site is running."), 403)
    body = request.get_json(silent=True) or {}
    try:
        result = updater.rollback(str(body.get("name") or "") or None)
    except updater.UpdateError as e:
        return error(str(e))
    except Exception as e:
        return error(tr("Could not roll back (code {code}).", code=_log_unexpected(e)), 500)
    updater.restart()
    return jsonify(result)


@app.post("/api/cache-test")
def api_cache_test():
    """Live check of the request cache: two identical requests to the main model (fractions of a cent)."""
    try:
        result = llm_client.cache_probe()
    except llm_client.LLMError as e:
        return error(str(e), 502)
    tokens = result.pop("tokens")
    result["usage"] = _spend(tokens, config.MODEL)
    return jsonify(result)


@app.get("/api/cache-advice")
def api_cache_advice():
    """Whether the selected model and provider support the request cache (per OpenRouter data). May take a second: a network request is made."""
    status, text = llm_client.cache_advice(config.MODEL, getattr(config, "PROVIDER", ""))
    return jsonify({"status": status, "text": text, "model": config.MODEL})


@app.get("/api/settings")
def api_settings_get():
    return jsonify(settings.current())


@app.post("/api/settings")
def api_settings_save():
    try:
        settings.save(request.get_json(silent=True) or {})
    except ValueError as e:
        return error(str(e))
    telegram_bot.start(app)   # if a Telegram bot token has just been entered, the bot starts at once
    return jsonify(settings.current())


@app.get("/api/telegram/status")
def api_telegram_status():
    return jsonify({k: v for k, v in telegram_bot.status.items() if k != "proxy"})


@app.post("/api/telegram/diagnose")
def api_telegram_diagnose():
    return jsonify({"lines": telegram_bot.diagnose()})


@app.get("/api/files")
def api_files():
    """List of texts (rules, knowledge bases, examples) for the editor in settings."""
    files = prompt_builder.editable_files()
    return jsonify({"files": [{"name": n, "label": label} for n, label in files.items()]})


@app.get("/api/file")
def api_file_get():
    name = request.args.get("name")
    if name not in prompt_builder.editable_files():
        return error(tr("This file cannot be opened."), 404)
    path = config.BASE_DIR / name
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    return jsonify({"name": name, "text": text})


@app.put("/api/file")
def api_file_save():
    data = request.get_json(silent=True) or {}
    name = data.get("name")
    if name not in prompt_builder.editable_files():
        return error(tr("This file cannot be changed."), 404)
    if name == "projects.json":                # projects are validated before writing: an error in the file must not break the site
        try:
            projects.parse(data.get("text") or "")
        except projects.ProjectsError as e:
            return error(tr("Projects were not saved: {err}", err=e))
    (config.BASE_DIR / name).write_text(data.get("text") or "", encoding="utf-8")
    if name == "projects.json":
        projects.refresh()
    _BG.submit(prompt_builder.warm_index)     # new and changed texts are indexed at once, not in the first question after an edit
    if name.startswith("kb/"):
        _BG.submit(stale.scan)                # the knowledge base changed: look for saved answers that may have become outdated
    return jsonify({"saved": True})


@app.post("/api/usage/reset")
def api_usage_reset():
    return jsonify({"usage": usage.reset()})


@app.get("/api/usage/history")
def api_usage_history():
    """All requests to the model (time, tokens, cost) for the chart. Stored in a file, survives a restart."""
    return jsonify({"entries": history.load()})


@app.post("/api/usage/history/clear")
def api_usage_history_clear():
    history.clear()
    return jsonify({"entries": []})


@app.get("/api/openrouter/key")
def api_openrouter_key():
    """Spending per key straight from OpenRouter: today, week, month, total, remaining limit."""
    try:
        return jsonify(openrouter_stats.key_info())
    except openrouter_stats.ORError as e:
        return error(str(e), 502)


@app.get("/api/openrouter/activity")
def api_openrouter_activity():
    """Daily spending for 30 days from OpenRouter (needs a management key)."""
    try:
        return jsonify({"days": openrouter_stats.activity()})
    except openrouter_stats.ORError as e:
        return error(str(e), 502)


def _log_unexpected(e):
    """The full error goes to the server log; the client gets only a short code to search for in the log."""
    error_id = uuid.uuid4().hex[:8]
    app.logger.exception("error_id=%s: %s", error_id, e)
    return error_id


@app.errorhandler(Exception)
def handle_unexpected(e):
    """Any unexpected error: an understandable reply instead of a crash."""
    if isinstance(e, HTTPException):            # 404, 405 etc. stay themselves instead of turning into an "internal error"
        return (jsonify({"error": e.description}), e.code) if request.path.startswith("/api/") else e
    error_id = _log_unexpected(e)
    if request.path.startswith("/api/"):
        return error(tr("Internal server error (code {code}). Details are in the server log.", code=error_id), 500)
    return tr("Server error (code {code}).", code=error_id), 500


# ---------- Commands in the server terminal ----------

def restart_server():
    """Restarts the server with the same command it was started with."""
    print("Restarting the server...", flush=True)
    args = [sys.executable] + sys.argv
    if os.name == "nt":          # on Windows execv is unreliable: start a new process and exit
        subprocess.Popen(args)
        os._exit(0)
    os.execv(sys.executable, args)


CONSOLE_HELP = ("Commands: restart, stop, help (this hint).")


def console_loop():
    """Reads commands from the terminal the server runs in. If there is no input (background start), exits quietly."""
    while True:
        try:
            line = input()
        except (EOFError, KeyboardInterrupt, OSError):
            return
        cmd = line.strip().lower()
        if cmd in ("restart", "r", "рестарт"):     # "рестарт" = Russian alias for restart
            restart_server()
        elif cmd in ("stop", "quit", "exit", "q"):
            print("Server stopped.", flush=True)
            os._exit(0)
        elif cmd in ("help", "?", "h"):
            print(CONSOLE_HELP, flush=True)
        elif cmd:
            print(f"Unknown command \"{cmd}\". {CONSOLE_HELP}", flush=True)


if __name__ == "__main__":
    print(f"Open in the browser: http://{config.HOST}:{config.PORT}")
    telegram_bot.start(app, verbose=True)   # Telegram bot, if its token is set (see README)
    jobs.start()              # daily backup and balance check
    if sys.stdin and sys.stdin.isatty():
        print(CONSOLE_HELP, flush=True)
        threading.Thread(target=console_loop, daemon=True).start()
    app.run(host=os.getenv("AICHAT_HOST", config.HOST), port=int(os.getenv("AICHAT_PORT", config.PORT)), debug=False, threaded=True)