"""Telegram-бот: тот же помощник оператора, только в Telegram.

Части:
  core.py      общие настройки, состояние запуска, журнал;
  tg_api.py    связь с Telegram (таймауты, маршруты, повторы);
  state.py     что бот помнит о каждом чате;
  logic.py     экраны и действия (вызывают те же /api/..., что и сайт);
  handlers.py  входящие сообщения, команды и кнопки; доступ только разрешённым Telegram ID;
  runner.py    long polling, автоперезапуск, один экземпляр.

Запускается вместе с сайтом, если задан токен (TELEGRAM_BOT_TOKEN в .env или поле в «Настройках»).
Разрешённые ID: TELEGRAM_ALLOWED_IDS в .env (через запятую) или config.py. Остальных бот молча игнорирует.
"""
from .core import status, TgError                  # noqa: F401
from .runner import start                          # noqa: F401
from .tg_api import diagnose, make_client, route_args, ROUTES   # noqa: F401
