"""Handlers for incoming messages, commands and buttons. Access only for allowed Telegram IDs."""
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
from .core import bot_tr, allowed_ids, log, MODE_NAMES, SETTING_NAMES, _lock, _pending, _images, TgError
from .tg_api import tg, kb, send, send_copyable, edit, load_image
from .state import _save, _chat, get_card
from .logic import call, menu_view, projects_view, ask, cache_view, find_entry, entry_view, usage_view, openrouter_view, settings_view, wait_for, handle_pending, save_card


def allowed(user_id):
    """Only allowed IDs (core.allowed_ids). Others are ignored silently, the attempt is written to the log."""
    ok = user_id in allowed_ids()
    if not ok:
        log.warning("message from a non-allowed Telegram ID %s ignored", user_id)
    return ok


def on_message(message):
    chat_id = message["chat"]["id"]
    user_id = (message.get("from") or {}).get("id")
    if message["chat"].get("type") != "private":
        return
    if not allowed(user_id):
        return
    text = (message.get("text") or message.get("caption") or "").strip()

    if text.startswith("/"):
        on_command(chat_id, user_id, text)
        return
    image = load_image(message)
    pending = _pending.pop(chat_id, None)
    if pending:
        if not text and not (image and pending["kind"] == "ticket"):
            _pending[chat_id] = pending
            send(chat_id, bot_tr("Waiting for text. Cancel: /cancel"))
            return
        handle_pending(chat_id, pending, text, image)
        return
    if not text and not image:
        send(chat_id, bot_tr("Send the client's question as text or a screenshot."))
        return
    ask(chat_id, text, [image] if image else None)


def on_command(chat_id, user_id, text):
    name, _, arg = text[1:].partition(" ")
    name, arg = name.split("@")[0].lower(), arg.strip()
    _pending.pop(chat_id, None)
    chat = _chat(chat_id)
    if name in ("start", "menu", "help"):
        send(chat_id, *menu_view(chat_id), html_mode=True)
    elif name in ("chat", "email"):
        with _lock:
            chat["mode"] = name
            _save()
        send(chat_id, bot_tr("Mode: {mode}. Project: {project}.", mode=MODE_NAMES[name], project=chat['project']))
    elif name == "project":
        send(chat_id, *projects_view(chat_id))
    elif name == "ticket":
        wait_for(chat_id, bot_tr("🎫 Send the text of the request (a screenshot is fine too), I will make the ticket title and description."), kind="ticket")
    elif name == "cache":
        send(chat_id, *cache_view(chat_id), html_mode=True)
    elif name == "tokens":
        send(chat_id, *usage_view(), html_mode=True)
    elif name == "settings":
        send(chat_id, *settings_view(), html_mode=True)
    elif name == "cancel":
        send(chat_id, bot_tr("Cancelled."))
    elif name == "id":
        send(chat_id, bot_tr("Your ID: {id}", id=user_id))
    else:
        send(chat_id, bot_tr("I don't know this command. Menu: /menu"))


def on_callback(query):
    chat_id = query["message"]["chat"]["id"]
    message_id = query["message"]["message_id"]
    user_id = query["from"]["id"]
    data = query.get("data") or ""
    if not allowed(user_id):
        return
    toast = ""
    try:
        toast = press(chat_id, message_id, data) or ""
    finally:
        try:
            tg("answerCallbackQuery", callback_query_id=query["id"], text=toast[:190])
        except TgError:
            pass


def press(chat_id, message_id, data):
    """Handles a button press. May return a short text for the popup hint."""
    key, _, arg = data.partition(":")
    chat = _chat(chat_id)
    show = lambda view: edit(chat_id, message_id, *view)

    def remember(**values):
        with _lock:
            chat.update(values)
            _save()

    # menu, mode, project
    if key == "menu":
        _pending.pop(chat_id, None)
        show(menu_view(chat_id))
    elif key == "m" and arg in MODE_NAMES:
        remember(mode=arg)
        show(menu_view(chat_id))
        return bot_tr("Mode: {mode}", mode=MODE_NAMES[arg])
    elif key == "pl":
        show(projects_view(chat_id))
    elif key == "p":
        names = list(projects.PROJECTS)
        if arg.isdigit() and int(arg) < len(names):
            remember(project=names[int(arg)])
        show(menu_view(chat_id))
        return bot_tr("Project: {project}", project=chat["project"])

    # buttons under the answer
    elif key in ("c", "e", "s", "r"):
        card = get_card(arg)
        if not card:
            return bot_tr("This answer is no longer found, send the question again")
        if key == "c":
            if not card.get("answer"):
                return bot_tr("The answer is empty")
            send_copyable(chat_id, card["answer"], bot_tr("Tap the text to copy it:"))
        elif key == "e":
            if card.get("answer"):
                send_copyable(chat_id, card["answer"], bot_tr("Current answer (tap to copy and correct):"))
            wait_for(chat_id, bot_tr("✏️ Send the new text of the answer in one message."), kind="edit", card=arg)
        elif key == "s":
            return save_card(card)
        else:
            ask(chat_id, card["question"].split("\n\nScreenshot content", 1)[0], _images.get(arg),
                skip_cache=True, mode=card["mode"], project=card["project"])

    # ticket
    elif key == "t":
        wait_for(chat_id, bot_tr("🎫 Send the text of the request, I will make the ticket title and description."), kind="ticket")

    # cache
    elif key == "k":
        show(cache_view(chat_id))
    elif key == "kp" and arg.isdigit():
        remember(cpage=int(arg))
        show(cache_view(chat_id))
    elif key == "kg":
        options = [""] + list(projects.GROUPS)
        current = chat["cgroup"] if chat["cgroup"] in options else ""
        remember(cgroup=options[(options.index(current) + 1) % len(options)], cpage=0)
        show(cache_view(chat_id))
    elif key == "km":
        options = ["", "chat", "email"]
        remember(cmode=options[(options.index(chat["cmode"]) + 1) % 3], cpage=0)
        show(cache_view(chat_id))
    elif key == "ks":
        wait_for(chat_id, bot_tr("🔎 Send a word or phrase to search the cache."), kind="search")
    elif key == "kx":
        remember(cq="", cpage=0)
        show(cache_view(chat_id))
    elif key == "kc" and chat["cgroup"]:
        show((bot_tr("Delete ALL entries of the group <b>{group}</b>? They cannot be restored.", group=html.escape(chat['cgroup'])),
              kb([(bot_tr("🗑 Yes, delete all"), "kcy"), (bot_tr("Cancel"), "k")])))
    elif key == "kcy" and chat["cgroup"]:
        r, err = call("POST", "/api/cache/clear", {"group": chat["cgroup"]})
        show(cache_view(chat_id))
        return err or bot_tr("Entries deleted: {n}", n=r['deleted'])
    elif key == "kv":
        show(entry_view(arg))
    elif key == "kcp":
        e = find_entry(arg)
        if not e:
            return bot_tr("Entry not found")
        send_copyable(chat_id, e["answer"], bot_tr("Tap the text to copy it:"))
    elif key in ("keq", "kea"):
        e = find_entry(arg)
        if not e:
            return bot_tr("Entry not found")
        field, word = ("question", bot_tr("of the question")) if key == "keq" else ("answer", bot_tr("of the answer"))
        send_copyable(chat_id, e[field], bot_tr("Now (tap to copy and correct):"))
        wait_for(chat_id, bot_tr("✏️ Send the new text {word} in one message.", word=word),
                 kind="entry_q" if key == "keq" else "entry_a", entry=arg)
    elif key == "kd":
        show((bot_tr("Delete this entry from the cache? It cannot be restored."),
              kb([(bot_tr("🗑 Yes, delete"), f"kdy:{arg}"), (bot_tr("Cancel"), f"kv:{arg}")])))
    elif key == "kdy":
        call("DELETE", f"/api/cache/{arg}")
        show(cache_view(chat_id))
        return bot_tr("Entry deleted")

    # tokens
    elif key == "u":
        show(usage_view())
    elif key == "uo":
        show(openrouter_view())
    elif key == "ur":
        show((bot_tr("Reset the token and cost counter?"),
              kb([(bot_tr("♻️ Yes, reset"), "ury"), (bot_tr("Cancel"), "u")])))
    elif key == "ury":
        call("POST", "/api/usage/reset")
        show(usage_view())
        return bot_tr("Counter reset")

    # settings
    elif key == "st":
        show(settings_view())
    elif key == "sv" and arg in SETTING_NAMES:
        wait_for(chat_id, bot_tr("✏️ {name}. Send the new value.", name=SETTING_NAMES[arg]), kind="setting", name=arg)


def handle(update):
    try:
        if "message" in update:
            on_message(update["message"])
        elif "callback_query" in update and update["callback_query"].get("message"):
            on_callback(update["callback_query"])
    except Exception as e:   # one error must not stop the bot
        log.exception("error while handling an update: %s", type(e).__name__)
        chat = (update.get("message") or update.get("callback_query", {}).get("message") or {}).get("chat")
        if chat:
            try:
                send(chat["id"], bot_tr("❌ That did not work: {err}\nTry again or /menu", err=(str(e)[:200] or type(e).__name__)))
            except TgError:
                pass
