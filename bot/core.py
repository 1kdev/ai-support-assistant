"""Общее для всех частей бота: настройки, состояние запуска, журнал."""
import logging
import os
import threading
from types import SimpleNamespace

import config

API = "https://api.telegram.org"
STATE_FILE = config.DATA_DIR / "telegram_bot.json"
PAGE = 6                 # записей кэша на одной странице
MAX_CARDS = 200          # сколько последних ответов помнить для кнопок под ними
LIMIT = 4000             # длина одного сообщения Telegram (предел 4096)

MODE_NAMES = {"chat": "💬 Чат", "email": "✉️ Email"}
SETTING_NAMES = {
    "MODEL": "Модель",
    "VISION_MODEL": "Модель для скриншотов",
    "TEMPERATURE": "Температура (0–2)",
    "CACHE_THRESHOLD": "Порог совпадения с кэшем, % (0–100)",
    "TOKEN_LIMIT": "Лимит токенов всего (0 = без лимита)",
}
COMMANDS = [
    ("menu", "Главное меню"),
    ("chat", "Режим: чат"),
    ("email", "Режим: email"),
    ("project", "Выбрать проект"),
    ("ticket", "Сделать тикет"),
    ("cache", "Кэш ответов"),
    ("tokens", "Токены и расходы"),
    ("settings", "Настройки"),
    ("cancel", "Отменить ввод"),
]

_lock = threading.RLock()
_pending = {}            # chat_id -> чего бот ждёт следующим сообщением
_images = {}             # id ответа -> картинки (только в памяти, для «Спросить модель»)
_clients = {}            # маршрут -> HTTP-клиент
rt = SimpleNamespace(app=None, token="", generation=0, state=None)

# что видит интерфейс: connecting / ok / stopped и последняя причина
status = {"state": "off", "error": "", "bot": "", "ipv4": False, "route": "auto"}

log = logging.getLogger("aichat.bot")
if not log.handlers:
    _h = logging.StreamHandler()
    _h.setFormatter(logging.Formatter("%(asctime)s bot %(levelname)s %(message)s"))
    log.addHandler(_h)
    log.setLevel(logging.INFO)
    log.propagate = False


class TgError(Exception):
    def __init__(self, text, network=False):
        super().__init__(text)
        self.network = network          # сеть не отвечает (а не Telegram отказал): токен тут ни при чём


def allowed_ids():
    """Разрешённые Telegram ID: TELEGRAM_ALLOWED_IDS в .env (через запятую), иначе config.py."""
    raw = os.getenv("TELEGRAM_ALLOWED_IDS", "")
    ids = {int(x) for x in raw.replace(" ", "").split(",") if x.strip().lstrip("-").isdigit()}
    return ids or set(getattr(config, "TELEGRAM_ALLOWED_IDS", ()))
