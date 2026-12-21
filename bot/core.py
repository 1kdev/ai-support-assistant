"""Shared parts of the bot: settings, startup state, log, and the bot_tr() translation helper."""
import logging
import os
import threading
from types import SimpleNamespace

import config

API = "https://api.telegram.org"
STATE_FILE = config.DATA_DIR / "telegram_bot.json"


def bot_tr(en, **params):
    """Translate a bot string. The bot runs outside web requests, so the language comes from the
    BOT_LANG environment variable (en or ru, default en); Russian texts are the shared RU dictionaries."""
    s = en
    if os.getenv("BOT_LANG", "en").strip().lower() == "ru":
        from services import i18n
        i18n._load()
        s = i18n._RU.get(en, en)
    return s.format(**params) if params else s

PAGE = 6                 # cache entries per page
MAX_CARDS = 200          # how many of the latest answers to remember for the buttons under them
LIMIT = 4000             # length of one Telegram message (the limit is 4096)

MODE_NAMES = {"chat": bot_tr("💬 Chat"), "email": "✉️ Email"}
SETTING_NAMES = {
    "MODEL": bot_tr("Model"),
    "VISION_MODEL": bot_tr("Model for screenshots"),
    "TEMPERATURE": bot_tr("Temperature (0–2)"),
    "CACHE_THRESHOLD": bot_tr("Cache match threshold, % (0–100)"),
    "TOKEN_LIMIT": bot_tr("Total token limit (0 = no limit)"),
}
COMMANDS = [
    ("menu", bot_tr("Main menu")),
    ("chat", bot_tr("Mode: chat")),
    ("email", bot_tr("Mode: email")),
    ("project", bot_tr("Choose a project")),
    ("ticket", bot_tr("Make a ticket")),
    ("cache", bot_tr("Answer cache")),
    ("tokens", bot_tr("Tokens and costs")),
    ("settings", bot_tr("Settings")),
    ("cancel", bot_tr("Cancel input")),
]

_lock = threading.RLock()
_pending = {}            # chat_id -> what the bot expects in the next message
_images = {}             # answer id -> images (in memory only, for "Ask the model")
_clients = {}            # route -> HTTP client
rt = SimpleNamespace(app=None, token="", generation=0, state=None)

# what the interface shows: connecting / ok / stopped and the last reason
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
        self.network = network          # the network does not respond (Telegram did not refuse): the token is not to blame


def allowed_ids():
    """Allowed Telegram IDs: TELEGRAM_ALLOWED_IDS in .env (comma-separated), otherwise config.py."""
    raw = os.getenv("TELEGRAM_ALLOWED_IDS", "")
    ids = {int(x) for x in raw.replace(" ", "").split(",") if x.strip().lstrip("-").isdigit()}
    return ids or set(getattr(config, "TELEGRAM_ALLOWED_IDS", ()))
