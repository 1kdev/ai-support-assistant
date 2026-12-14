"""Обработчики входящих сообщений, команд и кнопок. Доступ только разрешённым Telegram ID."""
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
from .core import allowed_ids, log, MODE_NAMES, SETTING_NAMES, _lock, _pending, _images, TgError
from .tg_api import tg, kb, send, send_copyable, edit, load_image
from .state import _save, _chat, get_card
from .logic import call, menu_view, projects_view, ask, cache_view, find_entry, entry_view, usage_view, openrouter_view, settings_view, wait_for, handle_pending, save_card


def allowed(user_id):
    """Только разрешённые ID (core.allowed_ids). Остальные игнорируются молча, попытка пишется в журнал."""
    ok = user_id in allowed_ids()
    if not ok:
        log.warning("сообщение от неразрешённого Telegram ID %s проигнорировано", user_id)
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
            send(chat_id, "Жду текст. Отмена: /cancel")
            return
        handle_pending(chat_id, pending, text, image)
        return
    if not text and not image:
        send(chat_id, "Пришлите вопрос клиента текстом или скриншотом.")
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
        send(chat_id, f"Режим: {MODE_NAMES[name]}. Проект: {chat['project']}.")
    elif name == "project":
        send(chat_id, *projects_view(chat_id))
    elif name == "ticket":
        wait_for(chat_id, "🎫 Пришлите текст обращения (можно со скриншотом), сделаю название и описание тикета.", kind="ticket")
    elif name == "cache":
        send(chat_id, *cache_view(chat_id), html_mode=True)
    elif name == "tokens":
        send(chat_id, *usage_view(), html_mode=True)
    elif name == "settings":
        send(chat_id, *settings_view(), html_mode=True)
    elif name == "cancel":
        send(chat_id, "Отменено.")
    elif name == "id":
        send(chat_id, f"Ваш ID: {user_id}")
    else:
        send(chat_id, "Не знаю такую команду. Меню: /menu")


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
    """Обрабатывает нажатие. Может вернуть короткий текст для всплывающей подсказки."""
    key, _, arg = data.partition(":")
    chat = _chat(chat_id)
    show = lambda view: edit(chat_id, message_id, *view)

    def remember(**values):
        with _lock:
            chat.update(values)
            _save()

    # меню, режим, проект
    if key == "menu":
        _pending.pop(chat_id, None)
        show(menu_view(chat_id))
    elif key == "m" and arg in MODE_NAMES:
        remember(mode=arg)
        show(menu_view(chat_id))
        return "Режим: " + MODE_NAMES[arg]
    elif key == "pl":
        show(projects_view(chat_id))
    elif key == "p":
        names = list(projects.PROJECTS)
        if arg.isdigit() and int(arg) < len(names):
            remember(project=names[int(arg)])
        show(menu_view(chat_id))
        return "Проект: " + chat["project"]

    # кнопки под ответом
    elif key in ("c", "e", "s", "r"):
        card = get_card(arg)
        if not card:
            return "Этот ответ уже не найден, пришлите вопрос заново"
        if key == "c":
            if not card.get("answer"):
                return "Ответ пустой"
            send_copyable(chat_id, card["answer"], "Нажмите на текст, чтобы скопировать:")
        elif key == "e":
            if card.get("answer"):
                send_copyable(chat_id, card["answer"], "Текущий ответ (нажмите, чтобы скопировать и поправить):")
            wait_for(chat_id, "✏️ Пришлите новый текст ответа одним сообщением.", kind="edit", card=arg)
        elif key == "s":
            return save_card(card)
        else:
            ask(chat_id, card["question"].split("\n\nScreenshot content", 1)[0], _images.get(arg),
                skip_cache=True, mode=card["mode"], project=card["project"])

    # тикет
    elif key == "t":
        wait_for(chat_id, "🎫 Пришлите текст обращения, сделаю название и описание тикета.", kind="ticket")

    # кэш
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
        wait_for(chat_id, "🔎 Пришлите слово или фразу для поиска по кэшу.", kind="search")
    elif key == "kx":
        remember(cq="", cpage=0)
        show(cache_view(chat_id))
    elif key == "kc" and chat["cgroup"]:
        show((f"Удалить ВСЕ записи группы <b>{html.escape(chat['cgroup'])}</b>? Вернуть их будет нельзя.",
              kb([("🗑 Да, удалить все", "kcy"), ("Отмена", "k")])))
    elif key == "kcy" and chat["cgroup"]:
        r, err = call("POST", "/api/cache/clear", {"group": chat["cgroup"]})
        show(cache_view(chat_id))
        return err or f"Удалено записей: {r['deleted']}"
    elif key == "kv":
        show(entry_view(arg))
    elif key == "kcp":
        e = find_entry(arg)
        if not e:
            return "Запись не найдена"
        send_copyable(chat_id, e["answer"], "Нажмите на текст, чтобы скопировать:")
    elif key in ("keq", "kea"):
        e = find_entry(arg)
        if not e:
            return "Запись не найдена"
        field, word = ("question", "вопроса") if key == "keq" else ("answer", "ответа")
        send_copyable(chat_id, e[field], "Сейчас (нажмите, чтобы скопировать и поправить):")
        wait_for(chat_id, f"✏️ Пришлите новый текст {word} одним сообщением.",
                 kind="entry_q" if key == "keq" else "entry_a", entry=arg)
    elif key == "kd":
        show(("Удалить эту запись из кэша? Вернуть её будет нельзя.",
              kb([("🗑 Да, удалить", f"kdy:{arg}"), ("Отмена", f"kv:{arg}")])))
    elif key == "kdy":
        call("DELETE", f"/api/cache/{arg}")
        show(cache_view(chat_id))
        return "Запись удалена"

    # токены
    elif key == "u":
        show(usage_view())
    elif key == "uo":
        show(openrouter_view())
    elif key == "ur":
        show(("Обнулить счётчик токенов и расходов?",
              kb([("♻️ Да, обнулить", "ury"), ("Отмена", "u")])))
    elif key == "ury":
        call("POST", "/api/usage/reset")
        show(usage_view())
        return "Счётчик обнулён"

    # настройки
    elif key == "st":
        show(settings_view())
    elif key == "sv" and arg in SETTING_NAMES:
        wait_for(chat_id, f"✏️ {SETTING_NAMES[arg]}. Пришлите новое значение.", kind="setting", name=arg)


def handle(update):
    try:
        if "message" in update:
            on_message(update["message"])
        elif "callback_query" in update and update["callback_query"].get("message"):
            on_callback(update["callback_query"])
    except Exception as e:   # одна ошибка не должна останавливать бота
        log.exception("ошибка при обработке обновления: %s", type(e).__name__)
        chat = (update.get("message") or update.get("callback_query", {}).get("message") or {}).get("chat")
        if chat:
            try:
                send(chat["id"], "❌ Не получилось: " + (str(e)[:200] or type(e).__name__) + "\nПопробуйте ещё раз или /menu")
            except TgError:
                pass
