"""Bot logic: screens and actions. The site does all the work: the bot calls the same /api/... as the browser."""
import base64
import html
import json
import os
import threading
import time
import uuid

import httpx

import config
from support import projects
from .core import bot_tr, log, PAGE, MODE_NAMES, SETTING_NAMES, _lock, _pending, _images, status, rt
from .tg_api import kb, send, edit, typing
from .state import _save, _chat, new_card, get_card


def call(method, path, body=None, query=None):
    """Returns (data, None) or (None, error text)."""
    # An internal call without the network. The aichat.internal mark is set only here, in the WSGI environment:
    # it cannot be forged from an HTTP request (headers end up in the environment as HTTP_*).
    try:
        with rt.app.test_client() as client:
            r = client.open(path, method=method, json=body, query_string=query, environ_base={"aichat.internal": "telegram"})
    except Exception as e:
        log.exception("internal call failed %s %s", method, path)
        return None, bot_tr("server failure ({err})", err=type(e).__name__)
    data = r.get_json(silent=True) or {}
    if r.status_code >= 400:
        log.warning("%s %s -> %s %s", method, path, r.status_code, str(data.get("error", ""))[:160])
        return None, data.get("error") or bot_tr("Error {code}", code=r.status_code)
    return data, None


def fmt(n):
    return f"{int(n):,}".replace(",", " ")


def menu_view(chat_id):
    chat = _chat(chat_id)
    lines = [bot_tr("<b>Operator assistant</b>"),
             bot_tr("Mode: <b>{mode}</b>", mode=MODE_NAMES[chat['mode']]),
             bot_tr("Project: <b>{project}</b>", project=html.escape(chat['project'])),
             "",
             bot_tr("Send the client's question as a regular message (a screenshot is fine too), I will answer.")]
    status, _ = call("GET", "/api/status")
    if status:
        if not status["api_ready"]:
            lines.append(bot_tr("\n⚠️ OpenRouter key is not set. Enter it on the website in \"Settings\"."))
        if status["empty_files"]:
            lines.append(bot_tr("\n⚠️ Empty texts: ") + html.escape(", ".join(status["empty_files"])))
    mark = lambda m: ("✅ " if chat["mode"] == m else "") + MODE_NAMES[m]
    markup = kb(
        [(mark("chat"), "m:chat"), (mark("email"), "m:email")],
        [(bot_tr("📁 Project: {project}", project=chat['project']), "pl")],
        [(bot_tr("🎫 Ticket"), "t"), (bot_tr("🗂 Cache"), "k")],
        [(bot_tr("📊 Tokens"), "u"), (bot_tr("⚙️ Settings"), "st")],
    )
    return "\n".join(lines), markup


def projects_view(chat_id):
    chat = _chat(chat_id)
    names = list(projects.PROJECTS)
    buttons = [(("✅ " if n == chat["project"] else "") + n, f"p:{i}") for i, n in enumerate(names)]
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    rows.append([(bot_tr("⬅️ Menu"), "menu")])
    return bot_tr("Choose a project. The choice is remembered."), kb(*rows)


def answer_keyboard(card_id, card):
    if card.get("unknown") and not card.get("answer"):
        return kb([(bot_tr("✏️ Write the answer"), f"e:{card_id}")])
    rows = [[(bot_tr("📋 Copy"), f"c:{card_id}"), (bot_tr("✏️ Edit"), f"e:{card_id}")],
            [(bot_tr("💾 Save to cache"), f"s:{card_id}")]]
    if card["source"] == "cache":
        rows[1].append((bot_tr("🤖 Ask the model"), f"r:{card_id}"))
    return kb(*rows)


def ask(chat_id, question, images=None, skip_cache=False, mode=None, project=None):
    chat = _chat(chat_id)
    mode, project = mode or chat["mode"], project or chat["project"]
    images = images or []
    with typing(chat_id):
        r, err = call("POST", "/api/answer", {
            "mode": mode, "project": project, "question": question,
            "images": images, "skip_cache": skip_cache,
        })
    if err:
        send(chat_id, "❌ " + err)
        return
    where = f"{MODE_NAMES[mode]} · {html.escape(project)}"
    seconds = bot_tr(" · {n} s", n=r['seconds']) if r.get("seconds") is not None else ""
    if r["source"] == "cache":
        head = [bot_tr("🗂 <b>From cache · match {score}%</b>", score=r['score']), where + seconds,
                bot_tr("Saved question: <i>{q}</i>", q=html.escape(r.get('cached_question') or ''))]
    else:
        title = f"⚠️ <b>{config.UNKNOWN_MARK}</b>" if r["unknown"] else bot_tr("🤖 <b>Model</b>")
        t = r.get("tokens") or {}
        head = [title, where + seconds,
                bot_tr("in {inp} (prompt cache {cached}) · out {out} · ${cost}",
                       inp=fmt(t.get('prompt_tokens', 0)), cached=fmt(t.get('cached_tokens', 0)), out=fmt(t.get('completion_tokens', 0)), cost=f"{t.get('cost', 0):.5f}")]
        if r.get("used_saved"):
            head.append(bot_tr("Saved answers taken into account:") + "\n" +
                        "\n".join("• " + html.escape(q[:150]) for q in r["used_saved"]))
        if r.get("screenshot_text"):
            head.append(bot_tr("Text from the screenshot:") + "\n<i>" + html.escape(r["screenshot_text"][:700]) + "</i>")
        if r["unknown"]:
            head.append(bot_tr("The knowledge base has no answer. Write the answer yourself and save it to the cache."))
    send(chat_id, "\n".join(head), html_mode=True)

    card = {"mode": mode, "project": project, "question": question, "source": r["source"],
            "answer": "" if r["unknown"] else r["answer"], "unknown": r["unknown"],
            "cache_id": r.get("cache_id"), "shot": r.get("screenshot_text") or ""}
    card_id = new_card(chat_id, **card)
    if images:
        _images[card_id] = images
    send(chat_id, card["answer"] or bot_tr("No answer."), answer_keyboard(card_id, card))


def cache_view(chat_id):
    chat = _chat(chat_id)
    data, err = call("GET", "/api/cache", query={"group": chat["cgroup"], "mode": chat["cmode"], "q": chat["cq"]})
    if err:
        return "❌ " + html.escape(err), kb([(bot_tr("⬅️ Menu"), "menu")])
    entries = data["entries"]
    pages = max(1, -(-len(entries) // PAGE))
    page = min(chat["cpage"], pages - 1)
    chat["cpage"] = page
    text = bot_tr("<b>Answer cache</b>\nEntries: {n} · page {page} of {pages}", n=len(entries), page=page + 1, pages=pages)
    if chat["cq"]:
        text += bot_tr("\nSearch: <i>{q}</i>", q=html.escape(chat['cq']))
    rows = [[((bot_tr("chat") if e["mode"] == "chat" else "email") + " · " + " ".join(e["question"].split())[:40],
              f"kv:{e['id']}")] for e in entries[page * PAGE:(page + 1) * PAGE]]
    nav = []
    if page > 0:
        nav.append(("◀️", f"kp:{page - 1}"))
    if page < pages - 1:
        nav.append(("▶️", f"kp:{page + 1}"))
    rows.append(nav)
    rows.append([(bot_tr("Group: {group}", group=chat['cgroup'] or bot_tr("all")), "kg"),
                 (bot_tr("Mode: {mode}", mode=MODE_NAMES.get(chat['cmode'], bot_tr("all"))), "km")])
    rows.append([(bot_tr("🔎 Search"), "ks")] + ([(bot_tr("✖️ Reset search"), "kx")] if chat["cq"] else []))
    if chat["cgroup"]:
        rows.append([(bot_tr("🗑 Clear group {group}", group=chat['cgroup']), "kc")])
    rows.append([(bot_tr("⬅️ Menu"), "menu")])
    return text, kb(*rows)


def find_entry(entry_id):
    data, _ = call("GET", "/api/cache")
    for e in (data or {}).get("entries", []):
        if e["id"] == entry_id:
            return e
    return None


def entry_view(entry_id):
    e = find_entry(entry_id)
    if not e:
        return bot_tr("Entry not found (maybe already deleted)."), kb([(bot_tr("⬅️ To the list"), "k")])
    mode = bot_tr("chat") if e["mode"] == "chat" else "email"
    answer = e["answer"] if len(e["answer"]) <= 2800 else e["answer"][:2800] + "…"
    text = (f"<i>{html.escape(e['group'])} · {mode} · {html.escape(e['date'])}</i>\n\n"
            + bot_tr("<b>Question</b>\n{q}\n\n<b>Answer</b>\n{a}", q=html.escape(e['question'][:800]), a=html.escape(answer)))
    markup = kb([(bot_tr("📋 Copy the answer"), f"kcp:{entry_id}")],
                [(bot_tr("✏️ Question"), f"keq:{entry_id}"), (bot_tr("✏️ Answer"), f"kea:{entry_id}")],
                [(bot_tr("🗑 Delete"), f"kd:{entry_id}")],
                [(bot_tr("⬅️ To the list"), "k")])
    return text, markup


def usage_view():
    status, err = call("GET", "/api/status")
    if err:
        return "❌ " + html.escape(err), kb([(bot_tr("⬅️ Menu"), "menu")])
    u = status["usage"]
    lines = [bot_tr("<b>Tokens and costs</b>"),
             bot_tr("Model requests: {n}", n=fmt(u['requests'])),
             bot_tr("Input: {n} (of which prompt cache {cached})", n=fmt(u['prompt_tokens']), cached=fmt(u['cached_tokens'])),
             bot_tr("Output: {n}", n=fmt(u['completion_tokens'])),
             bot_tr("Total: {n}", n=fmt(u['total_tokens'])),
             bot_tr("Spent: ${cost}", cost=f"{u['cost_usd']:.4f}")]
    if u["limit"]:
        lines.append(bot_tr("Limit: {n}", n=fmt(u['limit'])) + (bot_tr(" · ⚠️ reached") if u["limit_reached"] else ""))
    markup = kb([(bot_tr("🔄 Refresh"), "u"), ("📈 OpenRouter", "uo")],
                [(bot_tr("♻️ Reset the counter"), "ur")],
                [(bot_tr("⬅️ Menu"), "menu")])
    return "\n".join(lines), markup


def openrouter_view():
    d, err = call("GET", "/api/openrouter/key")
    back = kb([(bot_tr("⬅️ Tokens"), "u")])
    if err:
        return "❌ " + html.escape(err), back
    money = lambda v: f"${float(v or 0):.4f}"
    lines = [bot_tr("<b>Spending by OpenRouter key</b>"),
             bot_tr("Today: {v}", v=money(d['usage_daily'])),
             bot_tr("Week: {v}", v=money(d['usage_weekly'])),
             bot_tr("Month: {v}", v=money(d['usage_monthly'])),
             bot_tr("Total: {v}", v=money(d['usage']))]
    if d.get("limit") is not None:
        lines.append(bot_tr("Key limit: {limit}, remaining {left}", limit=money(d['limit']), left=money(d.get('limit_remaining'))))
    return "\n".join(lines), back


def settings_view():
    s, err = call("GET", "/api/settings")
    if err:
        return "❌ " + html.escape(err), kb([(bot_tr("⬅️ Menu"), "menu")])
    lines = [bot_tr("<b>Settings</b>")]
    lines += [f"{label}: <code>{html.escape(str(s[name]))}</code>" for name, label in SETTING_NAMES.items()]
    lines.append(bot_tr("OpenRouter key: ") + (bot_tr("set") if s["api_key_set"] else bot_tr("⚠️ not set")))
    lines.append(bot_tr("\nTap what to change. Keys, rule texts and knowledge bases are changed on the website."))
    rows = [[("✏️ " + label.split(" (")[0].split(",")[0], f"sv:{name}")] for name, label in SETTING_NAMES.items()]
    rows.append([(bot_tr("⬅️ Menu"), "menu")])
    return "\n".join(lines), kb(*rows)


def wait_for(chat_id, prompt, **pending):
    _pending[chat_id] = pending
    send(chat_id, prompt + bot_tr("\n\nCancel: /cancel"))


def handle_pending(chat_id, pending, text, image=None):
    kind = pending["kind"]
    if kind == "edit":                       # the corrected answer under a message
        card = get_card(pending["card"])
        if not card:
            send(chat_id, bot_tr("This answer is no longer found. Send the question again."))
            return
        with _lock:
            card["answer"] = text
            _save()
        send(chat_id, bot_tr("✏️ Answer corrected. To make it stick, press \"Save to cache\"."))
        send(chat_id, text, answer_keyboard(pending["card"], card))
    elif kind == "ticket":
        chat = _chat(chat_id)
        with typing(chat_id):
            r, err = call("POST", "/api/ticket", {"text": text, "project": chat["project"],
                                                  "images": [image] if image else []})
        if err:
            send(chat_id, "❌ " + err)
            return
        send(chat_id, bot_tr("🎫 <b>Ticket</b> (tap the text to copy it)\n\n"
                      "<b>Title</b>\n<code>{title}</code>\n\n"
                      "<b>Description</b>\n<code>{description}</code>", title=html.escape(r['title']), description=html.escape(r['description'])),
             kb([(bot_tr("🎫 Another ticket"), "t"), (bot_tr("⬅️ Menu"), "menu")]), html_mode=True)
    elif kind == "search":
        chat = _chat(chat_id)
        with _lock:
            chat["cq"], chat["cpage"] = text, 0
            _save()
        send(chat_id, *cache_view(chat_id), html_mode=True)
    elif kind in ("entry_q", "entry_a"):
        field = "question" if kind == "entry_q" else "answer"
        _, err = call("PUT", f"/api/cache/{pending['entry']}", {field: text})
        if err:
            send(chat_id, "❌ " + err)
            return
        send(chat_id, bot_tr("Entry updated ✅"))
        send(chat_id, *entry_view(pending["entry"]), html_mode=True)
    elif kind == "setting":
        value = text.replace(",", ".") if pending["name"] in ("TEMPERATURE",) else text
        _, err = call("POST", "/api/settings", {pending["name"]: value})
        send(chat_id, ("❌ " + err) if err else bot_tr("Saved ✅"))
        send(chat_id, *settings_view(), html_mode=True)


def save_card(card):
    """The "Save to cache" button: as on the site. Returns text for the popup hint."""
    if not card.get("answer"):
        return bot_tr("Write the answer first")
    if card["source"] == "cache" and card.get("cache_id"):
        _, err = call("PUT", f"/api/cache/{card['cache_id']}", {"answer": card["answer"]})
    else:
        question = card["question"]
        if card.get("shot"):   # question + the gist of the screenshot, so the entry does not fire on any similar text
            first = " ".join(l for l in card["shot"].split("\n") if l.strip())
            question += " [screenshot: " + first[:220] + "]"
        _, err = call("POST", "/api/cache", {"mode": card["mode"], "project": card["project"],
                                              "question": question, "answer": card["answer"]})
    return err or bot_tr("Saved to cache ✅")
