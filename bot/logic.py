"""Логика бота: экраны и действия. Всё считает сайт: бот вызывает те же /api/..., что и браузер."""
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
from .core import log, PAGE, MODE_NAMES, SETTING_NAMES, _lock, _pending, _images, status, rt
from .tg_api import kb, send, edit, typing
from .state import _save, _chat, new_card, get_card


def call(method, path, body=None, query=None):
    """Возвращает (данные, None) или (None, текст ошибки)."""
    # Внутренний вызов без сети. Метка aichat.internal ставится только здесь, в окружении WSGI:
    # из HTTP-запроса её подделать нельзя (заголовки попадают в окружение как HTTP_*).
    try:
        with rt.app.test_client() as client:
            r = client.open(path, method=method, json=body, query_string=query, environ_base={"aichat.internal": "telegram"})
    except Exception as e:
        log.exception("сбой внутреннего вызова %s %s", method, path)
        return None, f"сбой на сервере ({type(e).__name__})"
    data = r.get_json(silent=True) or {}
    if r.status_code >= 400:
        log.warning("%s %s -> %s %s", method, path, r.status_code, str(data.get("error", ""))[:160])
        return None, data.get("error") or f"Ошибка {r.status_code}"
    return data, None


def fmt(n):
    return f"{int(n):,}".replace(",", " ")


def menu_view(chat_id):
    chat = _chat(chat_id)
    lines = ["<b>Помощник оператора</b>",
             f"Режим: <b>{MODE_NAMES[chat['mode']]}</b>",
             f"Проект: <b>{html.escape(chat['project'])}</b>",
             "",
             "Пришлите вопрос клиента обычным сообщением (можно со скриншотом), я отвечу."]
    status, _ = call("GET", "/api/status")
    if status:
        if not status["api_ready"]:
            lines.append("\n⚠️ Не задан ключ OpenRouter. Впишите его на сайте в «Настройках».")
        if status["empty_files"]:
            lines.append("\n⚠️ Пустые тексты: " + html.escape(", ".join(status["empty_files"])))
    mark = lambda m: ("✅ " if chat["mode"] == m else "") + MODE_NAMES[m]
    markup = kb(
        [(mark("chat"), "m:chat"), (mark("email"), "m:email")],
        [(f"📁 Проект: {chat['project']}", "pl")],
        [("🎫 Тикет", "t"), ("🗂 Кэш", "k")],
        [("📊 Токены", "u"), ("⚙️ Настройки", "st")],
    )
    return "\n".join(lines), markup


def projects_view(chat_id):
    chat = _chat(chat_id)
    names = list(projects.PROJECTS)
    buttons = [(("✅ " if n == chat["project"] else "") + n, f"p:{i}") for i, n in enumerate(names)]
    rows = [buttons[i:i + 2] for i in range(0, len(buttons), 2)]
    rows.append([("⬅️ Меню", "menu")])
    return "Выберите проект. Выбор запоминается.", kb(*rows)


def answer_keyboard(card_id, card):
    if card.get("unknown") and not card.get("answer"):
        return kb([("✏️ Вписать ответ", f"e:{card_id}")])
    rows = [[("📋 Копировать", f"c:{card_id}"), ("✏️ Править", f"e:{card_id}")],
            [("💾 Сохранить в кэш", f"s:{card_id}")]]
    if card["source"] == "cache":
        rows[1].append(("🤖 Спросить модель", f"r:{card_id}"))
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
    seconds = f" · {r['seconds']} с" if r.get("seconds") is not None else ""
    if r["source"] == "cache":
        head = [f"🗂 <b>Из кэша · совпадение {r['score']}%</b>", where + seconds,
                f"Сохранённый вопрос: <i>{html.escape(r.get('cached_question') or '')}</i>"]
    else:
        title = "⚠️ <b>НЕ_ЗНАЮ</b>" if r["unknown"] else "🤖 <b>Модель</b>"
        t = r.get("tokens") or {}
        head = [title, where + seconds,
                f"вход {fmt(t.get('prompt_tokens', 0))} (кэш промпта {fmt(t.get('cached_tokens', 0))})"
                f" · выход {fmt(t.get('completion_tokens', 0))} · ${t.get('cost', 0):.5f}"]
        if r.get("used_saved"):
            head.append("Учтены сохранённые ответы:\n" +
                        "\n".join("• " + html.escape(q[:150]) for q in r["used_saved"]))
        if r.get("screenshot_text"):
            head.append("Текст со скриншота:\n<i>" + html.escape(r["screenshot_text"][:700]) + "</i>")
        if r["unknown"]:
            head.append("В базе знаний ответа нет. Впишите ответ сами и сохраните в кэш.")
    send(chat_id, "\n".join(head), html_mode=True)

    card = {"mode": mode, "project": project, "question": question, "source": r["source"],
            "answer": "" if r["unknown"] else r["answer"], "unknown": r["unknown"],
            "cache_id": r.get("cache_id"), "shot": r.get("screenshot_text") or ""}
    card_id = new_card(chat_id, **card)
    if images:
        _images[card_id] = images
    send(chat_id, card["answer"] or "Ответа нет.", answer_keyboard(card_id, card))


def cache_view(chat_id):
    chat = _chat(chat_id)
    data, err = call("GET", "/api/cache", query={"group": chat["cgroup"], "mode": chat["cmode"], "q": chat["cq"]})
    if err:
        return "❌ " + html.escape(err), kb([("⬅️ Меню", "menu")])
    entries = data["entries"]
    pages = max(1, -(-len(entries) // PAGE))
    page = min(chat["cpage"], pages - 1)
    chat["cpage"] = page
    text = f"<b>Кэш ответов</b>\nЗаписей: {len(entries)} · страница {page + 1} из {pages}"
    if chat["cq"]:
        text += f"\nПоиск: <i>{html.escape(chat['cq'])}</i>"
    rows = [[(("чат" if e["mode"] == "chat" else "email") + " · " + " ".join(e["question"].split())[:40],
              f"kv:{e['id']}")] for e in entries[page * PAGE:(page + 1) * PAGE]]
    nav = []
    if page > 0:
        nav.append(("◀️", f"kp:{page - 1}"))
    if page < pages - 1:
        nav.append(("▶️", f"kp:{page + 1}"))
    rows.append(nav)
    rows.append([(f"Группа: {chat['cgroup'] or 'все'}", "kg"),
                 (f"Режим: {MODE_NAMES.get(chat['cmode'], 'все')}", "km")])
    rows.append([("🔎 Поиск", "ks")] + ([("✖️ Сбросить поиск", "kx")] if chat["cq"] else []))
    if chat["cgroup"]:
        rows.append([(f"🗑 Очистить группу {chat['cgroup']}", "kc")])
    rows.append([("⬅️ Меню", "menu")])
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
        return "Запись не найдена (возможно, уже удалена).", kb([("⬅️ К списку", "k")])
    mode = "чат" if e["mode"] == "chat" else "email"
    answer = e["answer"] if len(e["answer"]) <= 2800 else e["answer"][:2800] + "…"
    text = (f"<i>{html.escape(e['group'])} · {mode} · {html.escape(e['date'])}</i>\n\n"
            f"<b>Вопрос</b>\n{html.escape(e['question'][:800])}\n\n<b>Ответ</b>\n{html.escape(answer)}")
    markup = kb([("📋 Копировать ответ", f"kcp:{entry_id}")],
                [("✏️ Вопрос", f"keq:{entry_id}"), ("✏️ Ответ", f"kea:{entry_id}")],
                [("🗑 Удалить", f"kd:{entry_id}")],
                [("⬅️ К списку", "k")])
    return text, markup


def usage_view():
    status, err = call("GET", "/api/status")
    if err:
        return "❌ " + html.escape(err), kb([("⬅️ Меню", "menu")])
    u = status["usage"]
    lines = ["<b>Токены и расходы</b>",
             f"Запросов к модели: {fmt(u['requests'])}",
             f"Вход: {fmt(u['prompt_tokens'])} (из них кэш промпта {fmt(u['cached_tokens'])})",
             f"Выход: {fmt(u['completion_tokens'])}",
             f"Всего: {fmt(u['total_tokens'])}",
             f"Списано: ${u['cost_usd']:.4f}"]
    if u["limit"]:
        lines.append(f"Лимит: {fmt(u['limit'])}" + (" · ⚠️ достигнут" if u["limit_reached"] else ""))
    markup = kb([("🔄 Обновить", "u"), ("📈 OpenRouter", "uo")],
                [("♻️ Обнулить счётчик", "ur")],
                [("⬅️ Меню", "menu")])
    return "\n".join(lines), markup


def openrouter_view():
    d, err = call("GET", "/api/openrouter/key")
    back = kb([("⬅️ Токены", "u")])
    if err:
        return "❌ " + html.escape(err), back
    money = lambda v: f"${float(v or 0):.4f}"
    lines = ["<b>Расход по ключу OpenRouter</b>",
             f"Сегодня: {money(d['usage_daily'])}",
             f"Неделя: {money(d['usage_weekly'])}",
             f"Месяц: {money(d['usage_monthly'])}",
             f"Всего: {money(d['usage'])}"]
    if d.get("limit") is not None:
        lines.append(f"Лимит ключа: {money(d['limit'])}, осталось {money(d.get('limit_remaining'))}")
    return "\n".join(lines), back


def settings_view():
    s, err = call("GET", "/api/settings")
    if err:
        return "❌ " + html.escape(err), kb([("⬅️ Меню", "menu")])
    lines = ["<b>Настройки</b>"]
    lines += [f"{label}: <code>{html.escape(str(s[name]))}</code>" for name, label in SETTING_NAMES.items()]
    lines.append("Ключ OpenRouter: " + ("задан" if s["api_key_set"] else "⚠️ не задан"))
    lines.append("\nНажмите, что изменить. Ключи, тексты правил и базы знаний меняются на сайте.")
    rows = [[("✏️ " + label.split(" (")[0].split(",")[0], f"sv:{name}")] for name, label in SETTING_NAMES.items()]
    rows.append([("⬅️ Меню", "menu")])
    return "\n".join(lines), kb(*rows)


def wait_for(chat_id, prompt, **pending):
    _pending[chat_id] = pending
    send(chat_id, prompt + "\n\nОтмена: /cancel")


def handle_pending(chat_id, pending, text, image=None):
    kind = pending["kind"]
    if kind == "edit":                       # исправленный ответ под сообщением
        card = get_card(pending["card"])
        if not card:
            send(chat_id, "Этот ответ уже не найден. Пришлите вопрос заново.")
            return
        with _lock:
            card["answer"] = text
            _save()
        send(chat_id, "✏️ Ответ исправлен. Чтобы он запомнился, нажмите «Сохранить в кэш».")
        send(chat_id, text, answer_keyboard(pending["card"], card))
    elif kind == "ticket":
        chat = _chat(chat_id)
        with typing(chat_id):
            r, err = call("POST", "/api/ticket", {"text": text, "project": chat["project"],
                                                  "images": [image] if image else []})
        if err:
            send(chat_id, "❌ " + err)
            return
        send(chat_id, "🎫 <b>Тикет</b> (нажмите на текст, чтобы скопировать)\n\n"
                      f"<b>Название</b>\n<code>{html.escape(r['title'])}</code>\n\n"
                      f"<b>Описание</b>\n<code>{html.escape(r['description'])}</code>",
             kb([("🎫 Ещё тикет", "t"), ("⬅️ Меню", "menu")]), html_mode=True)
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
        send(chat_id, "Запись обновлена ✅")
        send(chat_id, *entry_view(pending["entry"]), html_mode=True)
    elif kind == "setting":
        value = text.replace(",", ".") if pending["name"] in ("TEMPERATURE",) else text
        _, err = call("POST", "/api/settings", {pending["name"]: value})
        send(chat_id, ("❌ " + err) if err else "Сохранено ✅")
        send(chat_id, *settings_view(), html_mode=True)


def save_card(card):
    """Кнопка «Сохранить в кэш»: как на сайте. Возвращает текст для всплывающей подсказки."""
    if not card.get("answer"):
        return "Сначала впишите ответ"
    if card["source"] == "cache" and card.get("cache_id"):
        _, err = call("PUT", f"/api/cache/{card['cache_id']}", {"answer": card["answer"]})
    else:
        question = card["question"]
        if card.get("shot"):   # вопрос + суть скриншота, чтобы запись не срабатывала на любой похожий текст
            first = " ".join(l for l in card["shot"].split("\n") if l.strip())
            question += " [screenshot: " + first[:220] + "]"
        _, err = call("POST", "/api/cache", {"mode": card["mode"], "project": card["project"],
                                              "question": question, "answer": card["answer"]})
    return err or "Сохранено в кэш ✅"
