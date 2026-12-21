"""Bot state (data/telegram_bot.json): the chosen mode and project in each chat, answer cards."""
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
from .core import STATE_FILE, MAX_CARDS, _lock, _images, rt


def _load():
    if rt.state is None:
        rt.state = {"chats": {}, "cards": {}}
        if STATE_FILE.exists():
            try:
                with open(STATE_FILE, encoding="utf-8") as f:
                    rt.state.update(json.load(f))
            except ValueError:
                pass
    return rt.state


def _save():
    with _lock:
        cards = rt.state["cards"]
        for old in list(cards)[:-MAX_CARDS]:
            cards.pop(old, None)
            _images.pop(old, None)
        tmp = str(STATE_FILE) + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(rt.state, f, ensure_ascii=False, indent=1)
        os.replace(tmp, STATE_FILE)


def _chat(chat_id):
    """The remembered choice of this chat: mode, project, cache filters."""
    with _lock:
        chat = _load()["chats"].setdefault(str(chat_id), {})
        chat.setdefault("mode", "chat")
        if chat.get("project") not in projects.PROJECTS:
            chat["project"] = next(iter(projects.PROJECTS))
        chat.setdefault("cgroup", "")
        chat.setdefault("cmode", "")
        chat.setdefault("cq", "")
        chat.setdefault("cpage", 0)
        return chat


def new_card(chat_id, **fields):
    card_id = uuid.uuid4().hex[:10]
    with _lock:
        _load()["cards"][card_id] = {"chat": chat_id, **fields}
        _save()
    return card_id


def get_card(card_id):
    with _lock:
        return _load()["cards"].get(card_id)
