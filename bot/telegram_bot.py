"""Telegram bot: the same operator assistant, only inside Telegram.

Parts:
  core.py      shared settings, startup state, log;
  tg_api.py    communication with Telegram (timeouts, routes, retries);
  state.py     what the bot remembers about each chat;
  logic.py     screens and actions (they call the same /api/... as the site);
  handlers.py  incoming messages, commands and buttons; access only for allowed Telegram IDs;
  runner.py    long polling, automatic restart, one instance.

Starts together with the site if a token is set (TELEGRAM_BOT_TOKEN in .env or a field in "Settings").
Allowed IDs: TELEGRAM_ALLOWED_IDS in .env (comma-separated) or config.py. The bot silently ignores everyone else.
"""
from .core import status, TgError                  # noqa: F401
from .runner import start                          # noqa: F401
from .tg_api import diagnose, make_client, route_args, ROUTES   # noqa: F401
