"""Запуск бота: long polling (порты открывать не нужно), повторы с растущими паузами,
автоперезапуск цикла при любом сбое, один экземпляр на сервер (файловая блокировка)."""
import os
import threading
import time

import config
from .core import COMMANDS, _lock, TgError, status, _clients, rt, log, allowed_ids
from .tg_api import ROUTES, tg
from .state import _load
from .handlers import handle

LOCK_FILE = config.DATA_DIR / ".telegram_bot.lock"
_lock_fd = None
_workers = threading.BoundedSemaphore(8)        # не больше 8 обновлений обрабатываются одновременно


def _single_instance():
    """True, если этот процесс единственный, кто опрашивает Telegram с этим каталогом данных."""
    global _lock_fd
    if _lock_fd is not None:
        return True
    try:
        import fcntl
    except ImportError:                          # Windows: блокировки нет, полагаемся на ответ 409 от Telegram
        return True
    fd = os.open(LOCK_FILE, os.O_CREAT | os.O_RDWR, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        os.close(fd)
        return False
    _lock_fd = fd
    return True


def _next_route():
    i = ROUTES.index(status.get("route", "auto")) if status.get("route", "auto") in ROUTES else 0
    status["route"] = ROUTES[(i + 1) % len(ROUTES)]


def _menu_button():
    """Команды и кнопка мини-приложения видны только разрешённым ID (TELEGRAM_ALLOWED_IDS).
    Всем остальным: ни списка команд, ни кнопки (стандартная кнопка без команд не показывается)."""
    url = os.getenv("AUTH_PUBLIC_URL", "").rstrip("/")
    cmds = [{"command": c, "description": d} for c, d in COMMANDS]
    try:
        tg("deleteMyCommands")                                       # общий список команд: пустой
        tg("setChatMenuButton", menu_button={"type": "default"})     # общая кнопка: без команд её нет
        for uid in allowed_ids():
            tg("setMyCommands", commands=cmds, scope={"type": "chat", "chat_id": uid})
            if url.startswith("https://"):                           # Telegram открывает мини-приложения только по HTTPS
                tg("setChatMenuButton", chat_id=uid, menu_button={"type": "web_app", "text": "AI-Support", "web_app": {"url": url + "/tg"}})
            else:
                tg("setChatMenuButton", chat_id=uid, menu_button={"type": "commands"})
    except TgError as e:
        log.warning("команды и кнопка мини-приложения не настроены: %s", e)


def _connect(generation):
    """Ждёт, пока Telegram ответит на getMe. None: бот должен остановиться (неверный токен или перезапуск)."""
    attempt = 0
    while generation == rt.generation:
        try:
            me = tg("getMe", _timeout=15)
            _menu_button()
            return me
        except TgError as e:
            if not e.network:
                status.update(state="stopped", error=str(e))
                log.error("Telegram отклонил запуск: %s. Проверьте токен.", e)
                return None
            attempt += 1
            status.update(state="connecting", error=str(e))
            log.warning("нет связи с Telegram (%s), попытка %s, маршрут %s", e, attempt, status.get("route"))
            _next_route()
            time.sleep(min(2 ** min(attempt, 5), 30))
    return None


def _run_update(update):
    try:
        handle(update)
    finally:
        _workers.release()


def poll(generation):
    log.info("подключаюсь к Telegram")
    me = _connect(generation)
    if not me or generation != rt.generation:
        return
    status.update(state="ok", error="", bot=me.get("username", ""))
    log.info("бот запущен: @%s (маршрут %s)", me.get("username"), status["route"])
    offset, fails = 0, 0
    while generation == rt.generation:
        try:
            updates = tg("getUpdates", _timeout=65, offset=offset, timeout=50, allowed_updates=["message", "callback_query"])
            status.update(state="ok", error="")
        except TgError as e:
            text = str(e)
            if text.startswith("401"):
                status.update(state="stopped", error=text)
                log.error("Telegram не принял токен, бот остановлен")
                return
            fails += 1
            if text.startswith("409"):
                status.update(error="этот же бот запущен где-то ещё")
                log.warning("409: этот же токен опрашивается в другом месте (другой сервер или компьютер). Жду.")
                time.sleep(15)
            else:
                status.update(state="connecting", error=text)
                log.warning("getUpdates: %s (подряд ошибок: %s)", text, fails)
                if fails % 3 == 0:
                    _next_route()
                time.sleep(min(2 ** min(fails, 5), 30))
            continue
        fails = 0
        for update in updates:
            offset = update["update_id"] + 1
            if generation == rt.generation:
                _workers.acquire()
                threading.Thread(target=_run_update, args=(update,), daemon=True).start()


def _supervise(generation):
    """Если цикл опроса упал из-за непредвиденной ошибки, он запускается заново через паузу."""
    delay = 3
    while generation == rt.generation:
        started = time.time()
        try:
            poll(generation)
            if status.get("state") == "stopped":
                return                               # неверный токен: перезапуск не поможет
        except Exception:
            log.exception("цикл бота упал, перезапускаю через %s с", delay)
            status.update(state="connecting", error="перезапуск после сбоя")
        if generation != rt.generation:
            return
        delay = 3 if time.time() - started > 300 else min(delay * 2, 60)
        time.sleep(delay)


def start(app, token=None, verbose=False):
    """Запускает бота в фоне. Без токена ничего не делает. Повторный вызов с другим токеном перезапускает бота."""
    token = (token or os.getenv("TELEGRAM_BOT_TOKEN", "")).strip()
    if not token:
        if verbose:
            log.info("бот выключен: токен не задан (TELEGRAM_BOT_TOKEN в .env или «Настройки → Подключение»)")
        return False
    proxy = (getattr(config, "TELEGRAM_PROXY", "") or "").strip()
    changed = proxy != status.get("proxy", "")
    if token == rt.token and rt.app is not None and not changed:
        return False
    if not _single_instance():
        status.update(state="stopped", error="бот уже запущен другим процессом на этом сервере")
        log.error("бот не запущен: другой процесс уже держит %s", LOCK_FILE)
        return False
    status["proxy"] = proxy
    with _lock:
        rt.app, rt.token = app, token
        rt.generation += 1
        _clients.clear()
        status.update(state="connecting", error="", ipv4=False, route="auto")
        _load()
    threading.Thread(target=_supervise, args=(rt.generation,), daemon=True, name="telegram-bot").start()
    return True
