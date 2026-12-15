"""Настройки, которые меняются из интерфейса (раздел «Настройки»).

Значения по умолчанию лежат в config.py. Всё, что изменено в интерфейсе,
сохраняется в settings.json и при запуске накладывается поверх config.py.
Ключ API сохраняется в .env.
"""
import json
import os

from dotenv import set_key

import config

# Цвета (палитры) и дизайн (стиль) выбираются отдельно. Списки должны совпадать с index.html.
# Оставлены только основные варианты: стили Apple и Studio, навигация слева, окно чата iMessage или Telegram.
THEMES = (
    "auto",                                                                                    # как в системе
    "light", "sand", "ocean", "cream", "apple", "paper", "coffee", "studio",                   # светлые
    "dark", "sand-dark", "ocean-dark", "cream-dark", "apple-dark", "paper-dark", "coffee-dark", "studio-dark",  # тёмные пары
)
STYLES = ("apple", "studio")
NAVS = ("left",)
CHATS = ("imessage", "telegram")
LENGTHS = ("rules", "short", "medium", "long", "full", "custom")   # custom: свой диапазон
DEPTHS = ("short", "normal", "deep")
CACHE_TTLS = ("5m", "1h")
PROVIDER_RE = __import__("re").compile(r"^(sort:(price|throughput|latency)|[A-Za-z0-9][\w.\-]{0,59})$")
FONTS = ("auto", "sans", "serif", "mono", "rounded")
DENSITIES = ("auto", "compact", "comfy")
RADII = ("auto", "sharp", "round")
WIDTHS = ("auto", "narrow", "wide")
CHOICES = {"THEME": THEMES, "STYLE": STYLES, "NAV": NAVS, "CHAT": CHATS,
           "FONT": FONTS, "DENSITY": DENSITIES, "RADIUS": RADII, "WIDTH": WIDTHS,
           "CHAT_LENGTH": LENGTHS, "EMAIL_LENGTH": LENGTHS, "PROMPT_CACHE_TTL": CACHE_TTLS}
# пустая модель ассистента или служебная = основная; пустой провайдер = автоматически
MAY_BE_EMPTY = {"THINK_MODEL", "TELEGRAM_PROXY", "ASSISTANT_MODEL", "FAST_MODEL", "PROVIDER", "FALLBACK_MODEL", "UPDATE_URL", "UPDATE_REPO"}

# значения по умолчанию, config.py трогать не нужно
for _name, _default in (("THEME", "auto"), ("STYLE", "apple"), ("NAV", "left"), ("CHAT", "imessage"),
                        ("FONT", "auto"), ("DENSITY", "auto"), ("RADIUS", "auto"), ("WIDTH", "auto"),
                        ("CHAT_LENGTH_MIN", 300), ("CHAT_LENGTH_MAX", 800), ("EMAIL_SENTENCES_MIN", 5), ("EMAIL_SENTENCES_MAX", 8),
                        ("TOPIC_ENABLED", True), ("BACKUP_AUTO", True), ("BACKUP_KEEP", 14), ("BALANCE_WARN_USD", 1.0),
                        ("FEEDBACK_AUTO_RULES", True), ("VERIFY_ANSWERS", True), ("THINK_MODEL", ""),
                        ("TELEGRAM_PROXY", ""), ("REPEAT_GUARD", True), ("ASSISTANT_MODEL", ""), ("ASSISTANT_CODE_LOOKUP", True), ("ASSISTANT_LOOKUPS", 3), ("ASSISTANT_LOOKUP_CHARS", 16000), ("ASSISTANT_MAX_TOKENS", 1500), ("ASSISTANT_TEMPERATURE", 0.5), ("ASSISTANT_CONTEXT_MESSAGES", 10), ("ASSISTANT_SUMMARY_EVERY", 8), ("ASSISTANT_MESSAGE_MAX", 8000), ("ASSISTANT_MAX_CHATS", 30), ("FAST_MODEL", ""), ("FALLBACK_MODEL", ""), ("PROVIDER", ""), ("STREAM", True), ("PROMPT_CACHE", True),
                        ("PROMPT_CACHE_TTL", "5m"), ("KB_SEARCH", True), ("KB_BUDGET", 14000), ("LENGTH_REWRITE", True), ("UPDATE_URL", ""), ("UPDATE_REPO", ""), ("UPDATE_BRANCH", "main"), ("UPDATE_AUTO", False)):
    if not hasattr(config, _name):
        setattr(config, _name, _default)

SETTINGS_FILE = config.DATA_DIR / "settings.json"
ENV_FILE = config.BASE_DIR / ".env"

# Что можно менять: имя в config.py -> (тип, минимум, максимум)
EDITABLE = {
    "MODEL": (str, None, None),
    "TEMPERATURE": (float, 0, 2),
    "CACHE_THRESHOLD": (int, 0, 100),
    "TOKEN_LIMIT": (int, 0, 10**12),
    "THEME": (str, None, None),
    "STYLE": (str, None, None),
    "NAV": (str, None, None),
    "CHAT": (str, None, None),
    "VISION_MODEL": (str, None, None),
    "FONT": (str, None, None),
    "DENSITY": (str, None, None),
    "RADIUS": (str, None, None),
    "WIDTH": (str, None, None),
    "CHAT_LENGTH": (str, None, None),
    "CHAT_LENGTH_MIN": (int, 20, 6000),
    "CHAT_LENGTH_MAX": (int, 40, 8000),
    "EMAIL_SENTENCES_MIN": (int, 1, 40),
    "EMAIL_SENTENCES_MAX": (int, 1, 60),
    "EMAIL_LENGTH": (str, None, None),
    "ASSISTANT_MODEL": (str, None, None),
    "ASSISTANT_CODE_LOOKUP": (bool, None, None),
    "REPEAT_GUARD": (bool, None, None),
    "ASSISTANT_MAX_TOKENS": (int, 200, 8000),
    "TOPIC_ENABLED": (bool, None, None),
    "BACKUP_AUTO": (bool, None, None),
    "BACKUP_KEEP": (int, 1, 200),
    "BALANCE_WARN_USD": (float, 0, 100000),
    "FEEDBACK_AUTO_RULES": (bool, None, None),
    "FAST_MODEL": (str, None, None),
    "FALLBACK_MODEL": (str, None, None),
    "THINK_MODEL": (str, None, None),
    "VERIFY_ANSWERS": (bool, None, None),
    "PROVIDER": (str, None, None),
    "STREAM": (bool, None, None),
    "PROMPT_CACHE": (bool, None, None),
    "PROMPT_CACHE_TTL": (str, None, None),
    "KB_SEARCH": (bool, None, None),
    "KB_BUDGET": (int, 2000, 80000),
    "LENGTH_REWRITE": (bool, None, None),
    "UPDATE_URL": (str, None, None),
    "UPDATE_REPO": (str, None, None),
    "TELEGRAM_PROXY": (str, None, None),
    "UPDATE_BRANCH": (str, None, None),
    "UPDATE_AUTO": (bool, None, None),
}


def load():
    """Вызывается при запуске: накладывает settings.json на config.py."""
    if not SETTINGS_FILE.exists():
        return
    with open(SETTINGS_FILE, encoding="utf-8") as f:
        saved = json.load(f)
    for name, value in saved.items():
        if name not in EDITABLE:
            continue
        if name in CHOICES and value not in CHOICES[name]:
            continue   # устаревшее или испорченное значение: остаётся значение по умолчанию
        setattr(config, name, value)
    for name, allowed in CHOICES.items():
        if getattr(config, name) not in allowed:
            setattr(config, name, allowed[0])


def current():
    """Текущие значения для интерфейса. Сам ключ API наружу не отдаётся."""
    values = {name: getattr(config, name) for name in EDITABLE}
    values["api_key_set"] = bool(config.API_KEY)
    values["mgmt_key_set"] = bool(config.MANAGEMENT_KEY)
    values["tg_token_set"] = bool(os.getenv("TELEGRAM_BOT_TOKEN"))
    return values


def save(data):
    """Проверяет и сохраняет настройки. При ошибке бросает ValueError с понятным текстом."""
    cleaned = {}
    for name, (kind, low, high) in EDITABLE.items():
        if name not in data:
            continue
        value = data[name]
        try:
            if kind is bool:
                value = value if isinstance(value, bool) else str(value).strip().lower() in ("1", "true", "yes", "on")
            elif kind is str:
                value = str(value).strip()
                if not value and name not in MAY_BE_EMPTY:
                    raise ValueError
                if name in CHOICES and value not in CHOICES[name]:
                    raise ValueError
                if name == "PROVIDER" and value and not PROVIDER_RE.match(value):
                    raise ValueError
            else:
                value = kind(value)
                if not low <= value <= high:
                    raise ValueError
        except (TypeError, ValueError):
            raise ValueError(f"Неверное значение параметра {name}.")
        cleaned[name] = value

    for low, high, what in (("CHAT_LENGTH_MIN", "CHAT_LENGTH_MAX", "длины ответа в чате"),
                            ("EMAIL_SENTENCES_MIN", "EMAIL_SENTENCES_MAX", "длины письма")):
        if cleaned.get(low, getattr(config, low)) > cleaned.get(high, getattr(config, high)):
            raise ValueError(f"Минимум {what} не может быть больше максимума.")
    for name, value in cleaned.items():
        setattr(config, name, value)
    for name, allowed in CHOICES.items():      # значение убранного варианта (старый стиль и т.п.) заменяется первым из оставшихся
        if getattr(config, name) not in allowed:
            setattr(config, name, allowed[0])
    if "PROMPT_CACHE" in cleaned or "MODEL" in cleaned or "PROVIDER" in cleaned:
        from services import llm_client
        llm_client._no_marker.clear()          # модели, у которых маркеры кэша когда-то отклонили, получают новую попытку
    all_values = {name: getattr(config, name) for name in EDITABLE}
    tmp = str(SETTINGS_FILE) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(all_values, f, ensure_ascii=False, indent=2)
    os.replace(tmp, SETTINGS_FILE)

    # Ключ API хранится в .env. Пустое поле означает «не менять».
    api_key = str(data.get("API_KEY") or "").strip()
    if api_key:
        set_key(str(ENV_FILE), "OPENROUTER_API_KEY", api_key)
        config.API_KEY = api_key

    # Management-ключ нужен только для графика по дням из OpenRouter. Пустое поле = «не менять».
    mgmt_key = str(data.get("MANAGEMENT_KEY") or "").strip()
    if mgmt_key:
        set_key(str(ENV_FILE), "OPENROUTER_MANAGEMENT_KEY", mgmt_key)
        config.MANAGEMENT_KEY = mgmt_key

    # Токен Telegram-бота (от @BotFather). Пустое поле = «не менять». Бот запускается сразу.
    tg_token = str(data.get("TELEGRAM_BOT_TOKEN") or "").strip()
    if tg_token:
        set_key(str(ENV_FILE), "TELEGRAM_BOT_TOKEN", tg_token)
        os.environ["TELEGRAM_BOT_TOKEN"] = tg_token