"""Bot startup: long polling (no ports to open), retries with growing pauses,
automatic restart of the loop after any failure, one instance per server (file lock)."""
import os
import threading
import time

import config
from .core import bot_tr, COMMANDS, _lock, TgError, status, _clients, rt, log, allowed_ids
from .tg_api import ROUTES, tg
from .state import _load
from .handlers import handle

LOCK_FILE = config.DATA_DIR / ".telegram_bot.lock"
_lock_fd = None
_workers = threading.BoundedSemaphore(8)        # at most 8 updates are processed at the same time


def _single_instance():
    """True if this process is the only one polling Telegram with this data directory."""
    global _lock_fd
    if _lock_fd is not None:
        return True
    try:
        import fcntl
    except ImportError:                          # Windows: no file locking, rely on Telegram's 409 answer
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
    """Commands and the mini-app button are visible only to allowed IDs (TELEGRAM_ALLOWED_IDS).
    Everyone else gets neither a command list nor a button (the default button without commands is not shown)."""
    url = os.getenv("AUTH_PUBLIC_URL", "").rstrip("/")
    cmds = [{"command": c, "description": d} for c, d in COMMANDS]
    try:
        tg("deleteMyCommands")                                       # the common command list: empty
        tg("setChatMenuButton", menu_button={"type": "default"})     # the common button: without commands there is none
        for uid in allowed_ids():
            tg("setMyCommands", commands=cmds, scope={"type": "chat", "chat_id": uid})
            if url.startswith("https://"):                           # Telegram opens mini apps only over HTTPS
                tg("setChatMenuButton", chat_id=uid, menu_button={"type": "web_app", "text": "AI-Support", "web_app": {"url": url + "/tg"}})
            else:
                tg("setChatMenuButton", chat_id=uid, menu_button={"type": "commands"})
    except TgError as e:
        log.warning("commands and the mini-app button were not set up: %s", e)


def _connect(generation):
    """Waits until Telegram answers getMe. None: the bot must stop (wrong token or restart)."""
    attempt = 0
    while generation == rt.generation:
        try:
            me = tg("getMe", _timeout=15)
            _menu_button()
            return me
        except TgError as e:
            if not e.network:
                status.update(state="stopped", error=str(e))
                log.error("Telegram rejected the start: %s. Check the token.", e)
                return None
            attempt += 1
            status.update(state="connecting", error=str(e))
            log.warning("no connection to Telegram (%s), attempt %s, route %s", e, attempt, status.get("route"))
            _next_route()
            time.sleep(min(2 ** min(attempt, 5), 30))
    return None


def _run_update(update):
    try:
        handle(update)
    finally:
        _workers.release()


def poll(generation):
    log.info("connecting to Telegram")
    me = _connect(generation)
    if not me or generation != rt.generation:
        return
    status.update(state="ok", error="", bot=me.get("username", ""))
    log.info("bot started: @%s (route %s)", me.get("username"), status["route"])
    offset, fails = 0, 0
    while generation == rt.generation:
        try:
            updates = tg("getUpdates", _timeout=65, offset=offset, timeout=50, allowed_updates=["message", "callback_query"])
            status.update(state="ok", error="")
        except TgError as e:
            text = str(e)
            if text.startswith("401"):
                status.update(state="stopped", error=text)
                log.error("Telegram did not accept the token, the bot is stopped")
                return
            fails += 1
            if text.startswith("409"):
                status.update(error=bot_tr("this same bot is running somewhere else"))
                log.warning("409: this same token is polled elsewhere (another server or computer). Waiting.")
                time.sleep(15)
            else:
                status.update(state="connecting", error=text)
                log.warning("getUpdates: %s (errors in a row: %s)", text, fails)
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
    """If the polling loop crashed on an unexpected error, it is started again after a pause."""
    delay = 3
    while generation == rt.generation:
        started = time.time()
        try:
            poll(generation)
            if status.get("state") == "stopped":
                return                               # wrong token: a restart will not help
        except Exception:
            log.exception("the bot loop crashed, restarting in %s s", delay)
            status.update(state="connecting", error=bot_tr("restart after a failure"))
        if generation != rt.generation:
            return
        delay = 3 if time.time() - started > 300 else min(delay * 2, 60)
        time.sleep(delay)


def start(app, token=None, verbose=False):
    """Starts the bot in the background. Does nothing without a token. A repeated call with another token restarts the bot."""
    token = (token or os.getenv("TELEGRAM_BOT_TOKEN", "")).strip()
    if not token:
        if verbose:
            log.info("bot is off: no token set (TELEGRAM_BOT_TOKEN in .env or \"Settings -> Connection\")")
        return False
    proxy = (getattr(config, "TELEGRAM_PROXY", "") or "").strip()
    changed = proxy != status.get("proxy", "")
    if token == rt.token and rt.app is not None and not changed:
        return False
    if not _single_instance():
        status.update(state="stopped", error=bot_tr("the bot is already running in another process on this server"))
        log.error("bot not started: another process already holds %s", LOCK_FILE)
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
