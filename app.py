"""Локальный помощник оператора поддержки. Запуск: python app.py"""
import json
import os
import re
import subprocess
import sys
import threading
import time
import uuid
import zipfile
from concurrent.futures import ThreadPoolExecutor

from werkzeug.exceptions import HTTPException
from flask import Flask, Response, jsonify, render_template, request, send_file, stream_with_context

import config                                                        # настройки (корень проекта)
from bot import telegram_bot                                         # Telegram-бот
from services import updater, backup, balance, events, history, jobs, llm_client, models, openrouter_stats, settings, usage   # модель, токены, настройки, копии, баланс
from study import assistant                                                       # раздел «Ассистент»
from services import attribution
from support import cache, chat_log, kb_search, chat_meta, checks, edits, feedback, projects, prompt_builder, report, rewrite, stale, textsub, ticket, topic   # ответы клиентам

updater.apply_seed()   # первая настройка обновлений из файла data/update_seed.json (если он есть)
settings.load()   # настройки из интерфейса поверх config.py
app = Flask(__name__)
try:
    import argon2, cryptography, pyotp, segno                           # noqa: F401  библиотеки входа
    from auth import web as auth_web                                    # вход: пароль + 2FA, сессии, права (см. auth/)
except ImportError as _missing:
    if os.environ.get("AICHAT_HEALED"):
        raise SystemExit(f"Не хватает частей программы ({_missing}). Установите библиотеки: python -m pip install -r requirements.txt")
    # Версию поставил старый установщик: он не знал папок auth/ и static/ и не ставил библиотеки.
    # Новый установщик уже на диске: дотягиваем тот же выпуск и библиотеки, затем перезапуск.
    print(f"Не хватает частей новой версии ({_missing}). Докачиваю их из репозитория…", flush=True)
    _plan = updater.inspect_remote()
    if _plan.get("files"):
        updater.apply(_plan.get("token"))
    subprocess.run([sys.executable, "-m", "pip", "install", "-q", "-r", os.path.join(os.path.dirname(os.path.abspath(__file__)), "requirements.txt")], check=False)
    print("Готово, перезапускаю сайт…", flush=True)
    os.environ["AICHAT_HEALED"] = "1"
    os.execv(sys.executable, [sys.executable] + sys.argv)
auth_web.install(app)


@app.before_request
def _projects_fresh():
    projects.refresh()                     # projects.json поправили вручную: новые проекты видны без перезапуска

app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024
MAX_IMAGES = 4


def clean_images(raw):
    """Только data:image/..., не больше MAX_IMAGES штук и ~8 МБ каждая."""
    out = []
    for item in (raw if isinstance(raw, list) else [])[:MAX_IMAGES]:
        if isinstance(item, str) and item.startswith("data:image/") and len(item) < 8_000_000:
            out.append(item)
    return out

MODES = ("chat", "email")
_BG = ThreadPoolExecutor(max_workers=6, thread_name_prefix="bg")     # короткие фоновые запросы (тема обращения и т.п.)



def error(message, status=400):
    return jsonify({"error": message}), status


def _reply_id(reply):
    entry_id = reply.get("entry_id") if isinstance(reply, dict) else None
    return entry_id if isinstance(entry_id, str) and len(entry_id) <= 64 else ""


def _log(mode, data, project, question, answer, source, images=0, stats=None, topic_name="", tone="", summary=""):
    """Запись в локальную историю окна. Только если интерфейс прислал номер окна (chat).
    stats: токены и время ответа, показываются в истории. Ошибка истории никогда не ломает сам ответ."""
    if not data.get("chat"):
        return None
    try:
        reply = data.get("reply_to")
        chat_id, entry_id = chat_log.add(mode, data["chat"], project,
                                         question or ("(скриншот без текста)" if images else ""),
                                         answer, source, images, topic_name, tone,
                                         reply=str(reply.get("answer") or "").strip() if isinstance(reply, dict) else "",
                                         reply_id=_reply_id(reply), summary=summary)
        if stats:
            chat_meta.set_stats(entry_id, stats)
        # «Спросить модель» после ответа из кэша: прежняя запись заменена новой, её в окне больше нет
        old = data.get("replace_entry")
        if isinstance(old, str) and old and len(old) <= 64:
            chat_meta.hide(old)
        return {"mode": mode, "chat": chat_id, "entry": entry_id}
    except Exception as e:
        app.logger.warning("История не записана: %s", e)
        return None


@app.get("/")
def index():
    a = auth_web.current()
    from services import version as _v
    if not attribution.ok():                                            # подпись автора обязательна (LICENSE, раздел 2)
        return attribution.PAGE, 503
    return render_template("index.html", csrf=a["csrf"], me=a["username"], role=a["role"], ver=auth_web.static_ver(getattr(_v, "VERSION", "1")),
                           author=attribution.LABEL, author_url=attribution.URL)


@app.get("/api/status")
def api_status():
    """Всё, что нужно интерфейсу при загрузке."""
    return jsonify({
        "projects": [{"name": n, "group": projects.group_of(n)} for n in projects.PROJECTS],
        "groups": list(projects.GROUPS),
        "model": config.MODEL,
        "empty_files": prompt_builder.empty_files(),
        "api_ready": bool(config.API_KEY),
        "usage": usage.summary(),
    })


def _topic_result(future):
    """Тема и тон из фонового запроса: ({"topic", "tone"}, токены). Не успели или ошибка: пусто, ответ из-за этого не ждёт и не падает."""
    if future is None:
        return {"topic": "", "tone": ""}, None
    try:
        return future.result(timeout=4)      # тема не важна настолько, чтобы держать готовый ответ дольше
    except Exception:
        return {"topic": "", "tone": ""}, None


def _spend(tokens, model):
    """Расход служебного запроса идёт в общий счётчик и в график."""
    before = usage.summary()["cost_usd"]
    total = usage.add(**tokens)
    history.add(tokens, total["cost_usd"] - before, model)
    return total


class ApiError(Exception):
    """Ошибка с текстом для оператора и кодом ответа."""
    def __init__(self, message, status=400):
        super().__init__(message)
        self.status = status


def _model_stream(messages, mode, session, stream, clock=None, web=False, think=False):
    """Один запрос к основной модели. Генератор: отдаёт ("delta", текст), в конце возвращает (текст, токены).

    Первые символы придерживаются, пока не станет ясно, что модель не ответила «НЕ_ЗНАЮ»: такой ответ оператору
    не показывается, вместо него запрос повторяется со всей базой знаний."""
    clock = clock if clock is not None else {}
    clock.setdefault("start", time.perf_counter())
    mark, held, state = config.UNKNOWN_MARK, "", None      # state: None = ещё неясно, True = «НЕ_ЗНАЮ», False = обычный ответ
    end = None
    model = (getattr(config, "THINK_MODEL", "") or None) if think else None      # «Размышление»: можно отдать ответ более сильной модели
    for ev in llm_client.ask_stream(messages, model=model, max_tokens=prompt_builder.answer_tokens(mode), session=session, stream=stream, web=web, think=think):
        if ev[0] == "reset":                                   # ответ начала писать запасная модель
            held, state = "", None
            yield ("reset",)
        elif ev[0] == "end":
            end = ev
            clock["end"] = time.perf_counter()
        elif state is False:
            clock.setdefault("first", time.perf_counter())
            yield ev
        elif state is None:
            held += ev[1]
            if len(held.lstrip()) >= len(mark):
                state = held.lstrip().startswith(mark)
                if not state:
                    clock.setdefault("first", time.perf_counter())
                    yield ("delta", held)
    if state is None and end and not end[1].lstrip().startswith(mark):
        yield ("delta", end[1])                                # очень короткий ответ целиком
    return end[1], end[2], end[3]


_SHOT_WORDS = re.compile(r"screenshot|скриншот|скрин|captura|capture d|ekran görüntü|tangkapan layar|لقطة", re.I)


def _answer_events(data, stream=True):
    """Ответ на вопрос клиента как поток событий (так ответ можно показывать по мере написания):
    ("delta", текст) пока модель пишет, ("reset",) если ответ пришлось начать заново, ("result", словарь) в конце.
    Любая ошибка: ApiError."""
    t0 = time.perf_counter()
    mode = data.get("mode")
    project = data.get("project")
    question = (data.get("question") or "").strip()
    raw_question = question   # как набрал оператор, для истории
    # Оператор дописывает русский комментарий после сообщения клиента: это указание модели, а не язык и не текст клиента
    question, note = prompt_builder.split_operator_note(question)
    images = clean_images(data.get("images"))
    web = bool(data.get("web"))              # галочка «Поиск в интернете»
    think = bool(data.get("think"))          # кнопка «Размышление»
    if not question and not images:
        raise ApiError("Вставьте вопрос клиента.")
    if not question:
        question = "The client sent a screenshot without text."
    if mode not in MODES:
        raise ApiError("Неизвестный режим.")
    if project not in projects.PROJECTS:
        raise ApiError("Неизвестный проект. Проверьте support/projects.py.")
    group = projects.group_of(project)
    # Тема обращения (служебная модель) считается параллельно со всем остальным; со скриншотом она ждёт его пересказа

    # Цитата открывает свою ветку. Последние ответы окна нужны только для обычной отправки.
    history_pairs, skip_titles = [], set()
    parent_summary = ""          # сохранённое резюме ветки до выбранного ответа (накопительное, см. chat_log.branch_summary)
    raw_reply = data.get("reply_to")
    entry_id = _reply_id(raw_reply)
    explicit_reply = isinstance(raw_reply, dict) and bool(entry_id or str(raw_reply.get("answer") or "").strip())
    reply_to = None
    if explicit_reply:
        reply_to = {"answer": str(raw_reply.get("answer") or "").strip()[:2000],
                    "question": prompt_builder.split_operator_note(str(raw_reply.get("question") or ""))[0][:800]}
    if data.get("chat"):
        try:
            skip = chat_meta.hidden_ids()
            old = data.get("replace_entry")
            if isinstance(old, str) and old:
                skip.add(old)
            if explicit_reply:
                branch = chat_log.reply_branch(mode, data["chat"], entry_id, skip)
                if branch:
                    selected = branch[-1]
                    parent_summary = chat_log.branch_summary(selected)
                    reply_to = {"question": prompt_builder.split_operator_note(selected.get("question", ""))[0][:800],
                                "answer": selected["answer"][:2000]}
                history_pairs = [(prompt_builder.split_operator_note(e.get("question", ""))[0][:600], e["answer"][:850])
                                 for e in branch[:-1]]
                source_ids = [e["id"] for e in branch[-3:]]
            else:
                history_pairs = [(prompt_builder.split_operator_note(q)[0], a)
                                 for q, a in chat_log.context(mode, data["chat"], None, skip)]
                source_ids = chat_log.recent_ids(mode, data["chat"], 3, skip) if history_pairs else []
            if source_ids and getattr(config, "REPEAT_GUARD", True):
                skip_titles = chat_meta.used_sources(source_ids)
        except Exception as e:
            app.logger.warning("Контекст диалога не прочитан: %s", e)

    # Тема и тон: очень короткое сообщение («Bacot lu», «да», «почему?») оценивается вместе с предыдущим вопросом клиента
    topic_text = question
    if len(question) < 40 and (history_pairs or reply_to):
        before = reply_to["question"] if reply_to and reply_to["question"] else (history_pairs[-1][0] if history_pairs else "")
        if before:
            topic_text = before[:600] + "\n\nClient's latest message: " + question
    f_topic = _BG.submit(topic.detect_full, topic_text, "") if not images else None

    # 1. Сначала кэш подтверждённых ответов.
    if not data.get("skip_cache") and not images and not note and not history_pairs and not reply_to and not web:   # с комментарием оператора кэш не используется
        hit = cache.find_similar(question, group, mode)
        # Другой сторонний сервис в вопросе: ответ из кэша не подходит, идём в модель.
        if hit and textsub.services_in(question) != textsub.services_in(hit[0]["question"]):
            hit = None
        if hit and _SHOT_WORDS.search(hit[0]["answer"]):        # ответ из кэша благодарит за скриншот, а его нет
            hit = None
        if hit:
            entry, score = hit
            cached_answer = textsub.adapt_answer(entry["answer"], project)
            info, topic_tokens = _topic_result(f_topic)
            topic_name = info["topic"]
            if topic_tokens:
                _spend(topic_tokens, llm_client.fast_model())
            seconds = round(time.perf_counter() - t0, 1)
            yield ("result", {
                "source": "cache",
                "topic": topic_name,
                "tone": info["tone"],
                "sources": [{"kind": "cache", "title": entry["question"][:120], "score": score}],
                "project_hint": projects.guess(question, project),
                "tokens": topic_tokens,
                "answer": cached_answer,
                "cached_question": entry["question"],
                "cache_id": entry["id"],
                "score": score,
                "unknown": False,
                "seconds": seconds,
                "log": _log(mode, data, project, raw_question, cached_answer, "cache", len(images),
                            stats={"seconds": seconds}, topic_name=topic_name, tone=info["tone"]),
            })
            return

    # 2. В кэше нет: запрос к модели.
    if usage.summary()["limit_reached"]:
        raise ApiError("Достигнут лимит токенов (TOKEN_LIMIT в config.py). "
                       "Запросы к модели остановлены, кэш продолжает работать.", 429)
    client_text = question                  # язык определяем по тексту клиента, а не по описанию скриншота
    prev = (reply_to["question"], reply_to["answer"]) if reply_to else (history_pairs[-1] if history_pairs else ("", ""))
    lang_src = (prev[0] + "\n" + client_text) if prev[0] else client_text
    shots, shot_tokens = "", None
    ctx, extra_tokens, f_web = {"web": web, "images": images or None}, [], None   # картинки видит сама основная модель, а не только пересказ    # цель клиента и найденное в интернете: в каждую сборку запроса
    # Три независимых дела идут одновременно: определение языка (иногда это запрос к служебной модели),
    # чтение скриншота и поиск по базе знаний (запрос эмбеддингов). Раньше они шли друг за другом.
    def _timed(fn, *args):
        t = time.perf_counter()
        out = fn(*args)
        return out, round(time.perf_counter() - t, 1)
    non_latin = sum(ch.isalpha() and ord(ch) > 0x24F for ch in client_text) > 0.3 * max(1, sum(ch.isalpha() for ch in client_text))
    # Цель и тип сообщения (служебная модель, параллельно с языком): в чате всегда, тип решает, как начинать ответ
    need_goal = mode in ("chat", "email") or (reply_to and len(client_text) < 120) or (history_pairs and len(client_text) < 60) or web or non_latin
    with ThreadPoolExecutor(max_workers=4) as pool:
        f_lang = pool.submit(_timed, prompt_builder.detect_language, lang_src)
        f_goal = pool.submit(llm_client.client_goal, prev[0], prev[1], client_text, note, project,
                             history=history_pairs if reply_to else (), summarize_branch=bool(reply_to),
                             prev_summary=parent_summary) if need_goal else None
        if images:
            f_shots = pool.submit(llm_client.describe_images, images, question)
            try:
                shots, shot_tokens = f_shots.result()
            except llm_client.LLMError as e:
                raise ApiError(str(e), 502)
            f_topic = _BG.submit(topic.detect_full, client_text, shots)
            question = f"{question}\n\nScreenshot content (rough transcription by a helper model, for search only; the image itself is attached, rely on the image):\n{shots}"   # поиск идёт и по тексту скриншота
        # Цель клиента (служебная модель): короткий ответ на наше сообщение («iPhone») или поиск в интернете.
        # По цели («как разрешить уведомления на iPhone») подбираются статьи и сохранённые ответы, по ней же идёт поиск в сети.
        web_query = ""
        if f_goal is not None:
            try:
                goal, web_query, goal_tokens, kind, branch_summary = f_goal.result()
                ctx["kind"] = kind
                ctx["goal"] = goal
                ctx["branch_summary"] = branch_summary
                extra_tokens.append(goal_tokens)
            except Exception as e:
                app.logger.warning("Цель клиента не определена: %s", e)
            if web:
                f_web = pool.submit(llm_client.web_facts, ctx.get("goal") or question, web_query or ctx.get("goal") or question)
        search_text = prompt_builder.search_query(question, history_pairs, reply_to=reply_to, goal=ctx.get("goal", ""))
        f_rank = pool.submit(_timed, prompt_builder.rank_knowledge, group, project, search_text)
        (lang, lang_tokens), t_lang = f_lang.result()
        ranked, t_search = f_rank.result()
        if f_web is not None:
            try:
                facts, web_tokens = f_web.result()
                ctx["web_facts"] = facts
                extra_tokens.append(web_tokens)
            except Exception as e:
                app.logger.warning("Поиск в интернете не удался: %s", e)
    messages, search, used = prompt_builder.build_messages(mode, group, project, question, language=lang, note=note,
                                                           history=history_pairs, ranked=ranked or False, reply_to=reply_to, skip_titles=skip_titles, **ctx)
    sources = (messages[0].get("meta") or {}).get("sources", [])
    prompt_parts = (messages[0].get("meta") or {}).get("parts", [])      # откуда взят ответ: статьи, шаблоны, сохранённые ответы
    used_model = config.MODEL
    session = f"support-{group}-{mode}"      # запросы одного вида идут к одному провайдеру: кэш запроса не пропадает
    clock = {}
    t_prep = time.perf_counter() - t0                  # всё до запроса к модели: язык, скриншот, поиск по базе
    try:
        answer, tokens, used_model = yield from _model_stream(messages, mode, session, stream, clock, think=think)
        for extra in extra_tokens:                     # служебные запросы (цель клиента, поиск в интернете) входят в цену ответа
            tokens = {k: tokens[k] + (extra or {}).get(k, 0) for k in tokens}
        # Поиск мог не найти нужную статью. Тогда один раз спрашиваем с втрое большей подборкой статей (без отсечки по близости).
        # Раньше в этом случае уходила вся база целиком: около 34 тысяч токенов и +5-8 секунд, а ответ от каши статей лучше не становился.
        if search and config.KB_FULL_RETRY and config.UNKNOWN_MARK in answer:
            yield ("reset",)
            messages, _, used = prompt_builder.build_messages(mode, group, project, question, language=lang, note=note,
                                                              history=history_pairs, ranked=ranked or False, wide=True, reply_to=reply_to, skip_titles=skip_titles, **ctx)
            sources = (messages[0].get("meta") or {}).get("sources", [])
            prompt_parts = (messages[0].get("meta") or {}).get("parts", [])
            answer, again, used_model = yield from _model_stream(messages, mode, session, stream, think=think)
            tokens = {name: tokens[name] + again[name] for name in tokens}
        # клиент пишет дальше, а ответ повторяет прежние советы другими словами: один раз просим написать новый, по текущему сообщению
        if (history_pairs or reply_to) and config.UNKNOWN_MARK not in answer and getattr(config, "REPEAT_GUARD", True):
            prior = [a for _, a in history_pairs[-4:]] + ([reply_to["answer"]] if reply_to else [])
            if checks.repeat_share(answer, prior) >= 0.25:
                avoid = [x for a in prior[-3:] for x in checks._sentences(a)][:12]
                yield ("reset",)
                messages, _, used = prompt_builder.build_messages(mode, group, project, question, language=lang, note=note,
                                                                  history=history_pairs, ranked=ranked or False, reply_to=reply_to, avoid=avoid, skip_titles=skip_titles, **ctx)
                answer, again, used_model = yield from _model_stream(messages, mode, session, stream, think=think)
                tokens = {name: tokens[name] + again[name] for name in tokens}
        # Страж: основная модель проверяет ответ и только отмечает замечания оператору. Показанный ответ не переписывается: переписывание портило хорошие ответы.
        verdict = []
        if mode in ("chat", "email") and getattr(config, "VERIFY_ANSWERS", True) and config.UNKNOWN_MARK not in answer:
            try:
                sys_msg = messages[0]
                kb_part = sys_msg["content"][sys_msg.get("cache_split", 0):] if isinstance(sys_msg.get("content"), str) else ""
                guide = prompt_builder.app_guide(group)                 # гайд стоит в постоянной части, стражу его надо дать отдельно
                if guide:
                    kb_part = "APP GUIDE (verified in the app):\n" + guide + "\n\n" + kb_part
                limits = prompt_builder.for_group(prompt_builder.read_text(prompt_builder.RULES_DIR / "limits.md"), group)
                mode_rules = prompt_builder.for_group(prompt_builder.read_text(prompt_builder.RULES_DIR / f"{mode}.md"), group)
                if mode_rules:
                    kb_part = "RESPONSE RULES (operator rules for this reply: contacts, links, phrasing; supported):\n" + mode_rules + "\n\n" + kb_part
                if limits:                                              # ограничения и шаблоны оператора тоже в постоянной части: без них страж называет шаблон выдумкой
                    kb_part = "RESTRICTIONS (operator-approved rules and ready templates; their wording, links, timeframes and steps are SUPPORTED, never report them):\n" + limits + "\n\n" + kb_part
                verdict, v_tokens = llm_client.verify_answer(
                    answer, client_text, note, kb_part, prompt_builder.learned_rules(group, mode), ctx.get("kind", ""), bool(images), lang,
                    template=prompt_builder.read_text(prompt_builder.RULES_DIR / f"email_{group}.md") if mode == "email" else "")
                tokens = {k: tokens[k] + v_tokens[k] for k in tokens}
            except llm_client.LLMError as e:
                app.logger.warning("Проверка ответа не удалась: %s", e)
        # длина чата вне диапазона оператора: один раз просим переписать (модели часто пишут длиннее, чем просили)
        fit = ""            # что сделала подгонка длины: "" не нужна, rewritten, rejected (переписанное не подошло), error
        if mode == "chat" and getattr(config, "LENGTH_REWRITE", True) and config.UNKNOWN_MARK not in answer:
            low, high = checks.chat_range()
            size = len(answer.strip())
            if size > high or size < low:      # любой выход за диапазон оператора: до двух попыток переписать, потом жёсткая обрезка
                for attempt in range(2):
                    size = len(answer.strip())
                    if low <= size <= high:
                        break
                    try:
                        fixed_text, fix_len = llm_client.ask(
                            [{"role": "system", "content": "You edit support chat replies. Return ONLY the edited reply, in the same language, "
                                                           "same facts, steps, links and tone, no comments. Keep any empathy sentence and any thank-you for the client's idea. KEEP THE FORMATTING EXACTLY: the same paragraphs separated by "
                                                           "blank lines, numbered steps and list items each on their own line. Never merge paragraphs or steps into one block."},
                             {"role": "user", "content": f"Rewrite this reply so that it is between {low} and {high} characters including spaces, "
                                                         f"aim for about {int((low + high) / 2) if size > high else low + 40} (now {size}). "
                                                         + ("It is TOO LONG: remove the least important details and sentences, keep every essential step and link."
                                                            if size > high else "It is too short: add the missing important detail from the reply's own facts, without inventing anything.")
                                                         + f"\n\nReply:\n{answer}"}],
                            max_tokens=prompt_builder.answer_tokens(mode), temperature=0)
                        tokens = {k: tokens[k] + fix_len[k] for k in tokens}
                        new = fixed_text.strip()
                        keeps_layout = new.count("\n") >= min(answer.count("\n"), 2) and new.count("\n\n") >= min(answer.count("\n\n"), 1)
                        if new and keeps_layout and abs(len(new) - (low + high) / 2) < abs(size - (low + high) / 2):
                            answer = new          # берём, если ближе к диапазону, чем было
                            fit = "rewritten"
                        else:
                            fit = "rejected_layout" if new else "rejected_size"
                    except llm_client.LLMError:
                        fit = "error"
                        break
                if len(answer.strip()) > high:     # модель не уложилась: убираем хвост по абзацам, затем по предложениям
                    answer = checks.trim_to(answer, high)
                    fit = "trimmed"
        # страховка: клиент писал не по-английски, а ответ получился английским: переводим
        answer, fix_tokens = prompt_builder.ensure_language(answer, lang)
        answer = checks.strip_meta(answer)                       # без фраз вроде «The operator's note doesn't give…»
        answer = textsub.fix_platform(answer, project)          # сервис только выбранного приложения
        if mode == "email" and config.UNKNOWN_MARK not in answer:
            answer = checks.strip_hedge(answer)                          # without "I don't have a verified..." in email
            answer = checks.strip_handoff(answer)                        # без «передали разработчикам»
            answer, tpl_tokens = prompt_builder.ensure_email_template(answer, project, group, lang, question)   # письмо по шаблону: приветствие, вводная, ссылка, завершение
            if tpl_tokens:
                fix_tokens = {k: (fix_tokens or {}).get(k, 0) + tpl_tokens.get(k, 0) for k in tpl_tokens}
            answer = checks.clean_email(answer, project, group)      # строго по шаблону: без подписи, с названием приложения
            answer = checks.localize_email(answer, lang)                # приветствие и имя Alex на языке клиента
        elif mode == "chat":
            answer = checks.clean_app_names(answer, project, group)    # в чате называется выбранное приложение, а не другое
            answer = checks.strip_dev_site(answer, question)             # pebblelabs.example только по просьбе клиента
            answer = checks.strip_tail_question(answer)                  # без дежурного «Which option suits you better?» в конце
            answer = checks.strip_hedge(answer)                          # без «не могу подтвердить по источникам»
            answer = checks.strip_handoff(answer)                        # без «передали разработчикам»
            answer = checks.strip_greeting(answer)                       # без «Hi there.» в начале: оператор уже поздоровался
        # окно чата чат-виджет принимает не больше 1000 знаков: только в этом случае ответ сокращается (все пункты и ссылки остаются)
        CHAT_HARD_LIMIT = 1000
        if mode == "chat" and len(answer) > CHAT_HARD_LIMIT and config.UNKNOWN_MARK not in answer:
            for target in (900, 750, 650):
                try:
                    short, cut = llm_client.ask(
                        [{"role": "system", "content": "You shorten a support chat reply. Return ONLY the reply, same language. Keep every question answered, every numbered point, every step, "
                                                       "every link exactly as written, the opening thank-you or empathy sentence and the line breaks. Only make sentences much more compact: drop filler, never drop a point."},
                         {"role": "user", "content": f"The reply is {len(answer)} characters. Make it at most {target} characters, that is about {target // 6} words in total.\n\n{answer}"}],
                        max_tokens=prompt_builder.answer_tokens(mode), temperature=0)
                except llm_client.LLMError:
                    break
                tokens = {k: tokens[k] + cut[k] for k in tokens}
                if short.strip() and len(short.strip()) < len(answer):
                    answer = short.strip()
                if len(answer) <= CHAT_HARD_LIMIT:
                    break
            answer = checks.fit_points(answer, CHAT_HARD_LIMIT)      # страховка: пункты и ссылки остаются
        if fix_tokens:
            tokens = {k: tokens[k] + fix_tokens[k] for k in tokens}
    except llm_client.LLMError as e:
        raise ApiError(str(e), 502)
    if shot_tokens:
        tokens = {k: tokens[k] + shot_tokens[k] for k in tokens}
    if lang_tokens:
        tokens = {k: tokens[k] + lang_tokens[k] for k in tokens}
    info, topic_tokens = _topic_result(f_topic)                 # к этому времени служебная модель уже ответила
    topic_name = info["topic"]
    if topic_tokens:
        tokens = {k: tokens[k] + topic_tokens[k] for k in tokens}
    if search:   # расход на сам поиск (эмбеддинги) тоже идёт в счётчик
        tokens["prompt_tokens"] += search["prompt_tokens"]
        tokens["cost"] += search["cost"]

    before = usage.summary()["cost_usd"]
    total = usage.add(**tokens)
    history.add(tokens, total["cost_usd"] - before, config.MODEL)   # история для графика затрат
    seconds = round(time.perf_counter() - t0, 1)
    t_end = clock.get("end", time.perf_counter())
    timing = {"prep": round(t_prep, 1), "lang": t_lang, "search": t_search,
              "first": round(clock["first"] - clock["start"], 1) if "first" in clock else None,      # сколько модель думала до первого слова
              "model": round(t_end - clock["start"], 1) if "start" in clock else None,
              "after": round(time.perf_counter() - t0 - (t_end - t0), 1)}                           # длина, язык, тема после ответа модели

    if note and config.UNKNOWN_MARK not in answer and getattr(config, "LEARN_FROM_NOTES", True) and not data.get("_test"):
        _BG.submit(feedback.learn_from_note, project, client_text, note, answer)    # общий факт из приписки становится правилом
    yield ("result", {
        "source": "model",
        "timing": timing,
        "answer": answer,
        "unknown": config.UNKNOWN_MARK in answer,
        "verify": verdict,
        "think": think,
        "kind": ctx.get("kind", ""),
        "topic": topic_name,
        "tone": info["tone"],
        "sources": sources,
        "project_hint": projects.guess(client_text, project),
        "log": _log(mode, data, project, raw_question,
                    "" if config.UNKNOWN_MARK in answer else answer,
                    "unknown" if config.UNKNOWN_MARK in answer else "model", len(images),
                    stats={"tokens": tokens, "seconds": seconds, "timing": timing, "sources": sources[:14]}, topic_name=topic_name, tone=info["tone"],
                    summary=ctx.get("branch_summary") or ""),
        "tokens": tokens,
        "usage": total,
        "screenshot_text": shots,
        "client_question": client_text if note else "",   # без комментария оператора (для сохранения в кэш)
        "seconds": seconds,
        "used_saved": used,
        "context_used": len(history_pairs),
        "model": used_model,
        "fallback": used_model != config.MODEL,            # основная не ответила, ответила запасная
        "provider": llm_client.served(used_model),         # кто ответил: Anthropic, Alibaba...
        "language": lang,
        "fit": fit,
        "search_fallback": (search or {}).get("fallback", ""),
        "prompt_parts": prompt_parts,
    })


@app.post("/api/answer")
def api_answer():
    """Ответ целиком одним JSON (его же использует Telegram-бот)."""
    data = request.get_json(silent=True) or {}
    result = None
    try:
        for event in _answer_events(data, stream=False):
            if event[0] == "result":
                result = event[1]
    except ApiError as e:
        return error(str(e), e.status)
    return jsonify(result)


@app.post("/api/answer/stream")
def api_answer_stream():
    """Тот же ответ потоком: строки JSON одна за другой. Первые слова видны, пока модель ещё пишет.
    События: delta (кусок текста), reset (начать показ заново), result (итог), error."""
    data = request.get_json(silent=True) or {}

    def line(obj):
        return json.dumps(obj, ensure_ascii=False) + "\n"

    def generate():
        try:
            for event in _answer_events(data, stream=bool(config.STREAM)):
                if event[0] == "delta":
                    yield line({"event": "delta", "text": event[1]})
                elif event[0] == "reset":
                    yield line({"event": "reset"})
                else:
                    yield line({"event": "result", "result": event[1]})
        except ApiError as e:
            yield line({"event": "error", "error": str(e), "status": e.status})
        except Exception as e:
            app.logger.exception(e)
            yield line({"event": "error", "error": f"Внутренняя ошибка сервера (код {_log_unexpected(e)}).", "status": 500})

    return Response(stream_with_context(generate()), mimetype="application/x-ndjson",
                    headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# ---------- Проверка и правка готового ответа ----------

@app.post("/api/answer/check")
def api_answer_check():
    """Локальная проверка ответа по вашим правилам. Токены не тратит."""
    data = request.get_json(silent=True) or {}
    mode = data.get("mode") if data.get("mode") in MODES else "chat"
    return jsonify(checks.check_answer(str(data.get("answer") or ""), mode, str(data.get("language") or "")))


@app.post("/api/answer/sent")
def api_answer_sent():
    """Ответ скопирован: запоминается разница между черновиком модели и тем, что ушло клиенту (токены не тратятся)."""
    data = request.get_json(silent=True) or {}
    if data.get("project") not in projects.PROJECTS:
        return error("Неизвестный проект.")
    return jsonify(edits.record(data.get("mode") if data.get("mode") in MODES else "chat", data["project"], str(data.get("question") or ""),
                                str(data.get("original") or ""), str(data.get("final") or ""), entry=str(data.get("entry") or ""),
                                chat=str(data.get("chat") or ""), topic=str(data.get("topic") or "")))


@app.get("/api/edits")
def api_edits():
    return jsonify({"stats": edits.stats(), "items": edits.items(25)})


@app.post("/api/edits/analyze")
def api_edits_analyze():
    """Служебная модель ищет повторяющиеся привычки в ваших правках и предлагает правила."""
    if usage.summary()["limit_reached"]:
        return error("Достигнут лимит токенов. Запросы к модели остановлены.", 429)
    try:
        result, tokens = edits.analyze()
    except llm_client.LLMError as e:
        return error(str(e), 502)
    if tokens:
        result["usage"] = _spend(tokens, llm_client.fast_model())
    return jsonify(result)


@app.post("/api/prefetch")
def api_prefetch():
    """Оператор вставил вопрос, но ещё не отправил: заранее считаем вектор вопроса для поиска по базе и по кэшу ответов.
    Это ровно те тексты, которые потом использует ответ, поэтому он начинается быстрее. Ответ сразу, работа в фоне."""
    data = request.get_json(silent=True) or {}
    mode = data.get("mode") if data.get("mode") in MODES else "chat"
    question, _ = prompt_builder.split_operator_note((data.get("question") or "").strip()[:4000])
    if len(question) < 6 or not config.KB_SEARCH or not config.API_KEY:
        return jsonify({"ok": False})
    texts = [question]
    if data.get("chat"):
        try:
            pairs = [(prompt_builder.split_operator_note(q)[0], a) for q, a in chat_log.context(mode, data["chat"], None, chat_meta.hidden_ids())]
            if pairs:
                texts.append(prompt_builder.search_query(question, pairs))
        except Exception:
            pass
    _BG.submit(kb_search.prefetch, texts)
    return jsonify({"ok": True})


@app.post("/api/project/guess")
def api_project_guess():
    """Подсказка: какому проекту похож вопрос клиента (по названиям приложений и платформ, локально)."""
    data = request.get_json(silent=True) or {}
    return jsonify({"hint": projects.guess(str(data.get("text") or ""), str(data.get("current") or ""))})


# ---------- проверка качества: регрессия и сверка с FACT-правилами ----------
def _quality_answer(case):
    """Ответ на тестовый кейс обычным путём: без кэша, без истории окна, без обучения на пометке."""
    from support import quality
    data = {"mode": "chat", "project": case["project"], "question": case["question"], "skip_cache": True, "_test": True}
    img = quality.image_url(case.get("image", ""))
    if img:
        data["images"] = [img]
    r = None
    for ev in _answer_events(data, stream=False):
        if ev[0] == "result":
            r = ev[1]
    r = r or {}
    return r.get("answer", ""), {"verify": r.get("verify"), "seconds": r.get("seconds")}


@app.get("/api/admin/quality")
def api_quality():
    from support import quality
    return jsonify(quality.status())


@app.post("/api/admin/quality/run")
def api_quality_run():
    from support import quality
    return jsonify({"started": quality.start_run(_quality_answer)})


@app.post("/api/admin/quality/reconcile")
def api_quality_reconcile():
    from support import quality
    return jsonify({"started": quality.start_reconcile()})


@app.post("/api/admin/quality/cases")
def api_quality_add():
    from support import quality
    d = request.get_json(silent=True) or {}
    try:
        return jsonify(quality.add_case(str(d.get("project") or ""), str(d.get("question") or ""),
                                        [str(x) for x in d.get("expect") or []], [str(x) for x in d.get("forbid") or []]))
    except ValueError as e:
        return error(str(e))


@app.delete("/api/admin/quality/cases/<case_id>")
def api_quality_delete(case_id):
    from support import quality
    return jsonify({"deleted": quality.delete_case(case_id)})


@app.post("/api/admin/quality/kb/<item_id>/apply")
def api_quality_kb_apply(item_id):
    from support import quality
    try:
        item = quality.apply_kb_fix(item_id)
    except ValueError as e:
        return error(str(e))
    _BG.submit(prompt_builder.warm_index)
    _BG.submit(stale.scan)
    return jsonify({"ok": True, "file": item["file"]})


@app.post("/api/admin/quality/dismiss")
def api_quality_dismiss():
    from support import quality
    d = request.get_json(silent=True) or {}
    quality.dismiss(str(d.get("kind") or ""), str(d.get("id") or ""))
    return jsonify({"ok": True})


@app.get("/api/stale")
def api_stale():
    flags, scanned = stale.open_flags()
    return jsonify({"flags": flags, "scanned": scanned, "threshold": config.STALE_THRESHOLD})


@app.post("/api/stale/scan")
def api_stale_scan():
    try:
        return jsonify(stale.scan(rebaseline=bool((request.get_json(silent=True) or {}).get("rebaseline"))))
    except Exception as e:
        return error("Проверка не удалась (код %s)." % _log_unexpected(e), 502)


@app.post("/api/stale/<flag_id>/dismiss")
def api_stale_dismiss(flag_id):
    if not stale.dismiss(flag_id):
        return error("Эта отметка уже закрыта или не найдена. Обновите список.", 404)
    return jsonify({"done": True})


@app.post("/api/stale/<flag_id>/check")
def api_stale_check(flag_id):
    """Глубокая проверка одного ответа служебной моделью (только по вашей кнопке)."""
    if usage.summary()["limit_reached"]:
        return error("Достигнут лимит токенов. Запросы к модели остановлены.", 429)
    try:
        result, tokens = stale.deep_check(flag_id)
    except ValueError as e:
        return error(str(e), 404)
    except llm_client.LLMError as e:
        return error(str(e), 502)
    result["usage"] = _spend(tokens, llm_client.fast_model())
    return jsonify(result)


@app.post("/api/answer/rewrite")
def api_answer_rewrite():
    """«Короче», «Мягче», «Подробнее», «Перевести мне»: правка готового ответа служебной моделью."""
    data = request.get_json(silent=True) or {}
    if usage.summary()["limit_reached"]:
        return error("Достигнут лимит токенов. Запросы к модели остановлены.", 429)
    try:
        text, tokens = rewrite.run(data.get("action"), data.get("answer"), data.get("mode") if data.get("mode") in MODES else "chat")
    except ValueError as e:
        return error(str(e))
    except llm_client.LLMError as e:
        return error(str(e), 502)
    total = _spend(tokens, llm_client.fast_model())
    return jsonify({"text": text, "tokens": tokens, "usage": total, "model": llm_client.fast_model()})


@app.post("/api/answer/fix")
def api_answer_fix():
    """«Поправить»: оператор пишет поправку, основная модель переписывает ответ. По желанию поправка становится правилом."""
    data = request.get_json(silent=True) or {}
    if usage.summary()["limit_reached"]:
        return error("Достигнут лимит токенов. Запросы к модели остановлены.", 429)
    mode = data.get("mode") if data.get("mode") in MODES else "chat"
    project = data.get("project") if data.get("project") in projects.PROJECTS else ""
    question = prompt_builder.split_operator_note(str(data.get("question") or ""))[0]
    try:
        text, tokens = rewrite.fix(str(data.get("answer") or ""), str(data.get("correction") or ""), mode, project,
                                   question, str(data.get("language") or "")[:40])
    except ValueError as e:
        return error(str(e))
    except llm_client.LLMError as e:
        return error(str(e), 502)
    if mode == "email" and project:
        text = checks.clean_email(text, project, projects.group_of(project))
    total = _spend(tokens, config.MODEL)
    out = {"text": text, "tokens": tokens, "usage": total}
    if data.get("rule"):
        group = projects.group_of(project) if project else "all"
        try:
            rule, rtok = feedback.add_manual_rule(str(data.get("correction") or ""), group, mode)
            out["rule"] = rule
            if rtok:
                out["usage"] = _spend(rtok, llm_client.fast_model())
        except (ValueError, llm_client.LLMError) as e:
            out["rule_error"] = str(e)
    return jsonify(out)


# ---------- Оценка ответа и выученные правила ----------

@app.post("/api/feedback")
def api_feedback_add():
    data = request.get_json(silent=True) or {}
    if data.get("project") not in projects.PROJECTS:
        return error("Неизвестный проект.")
    try:
        item, tokens = feedback.submit(
            data.get("mode") if data.get("mode") in MODES else "chat", data["project"], str(data.get("question") or ""),
            str(data.get("answer") or ""), data.get("score"), str(data.get("comment") or ""), entry=str(data.get("entry") or ""),
            chat=str(data.get("chat") or ""), topic=str(data.get("topic") or ""), model=str(data.get("model") or config.MODEL),
            reasons=[str(r) for r in data.get("reasons") or [] if isinstance(r, str)][:7])
    except (ValueError, TypeError) as e:
        return error(str(e) if isinstance(e, ValueError) else "Оценка от 1 до 10.")
    out = {"item": item}
    if tokens:
        out["usage"] = _spend(tokens, llm_client.fast_model())
    return jsonify(out)


@app.get("/api/feedback")
def api_feedback_list():
    days = request.args.get("days", 30, type=int)
    return jsonify({"stats": feedback.stats(days), "items": feedback.items(40), "rules": feedback.rules(), "auto": bool(config.FEEDBACK_AUTO_RULES)})


@app.post("/api/feedback/<item_id>/example")
def api_feedback_example(item_id):
    """Оценка 8+ используется как образец стиля; здесь её можно исключить или вернуть."""
    on = bool((request.get_json(silent=True) or {}).get("on"))
    try:
        return jsonify({"example": feedback.set_example(item_id, on)})
    except ValueError as e:
        return error(str(e), 404)


@app.post("/api/feedback/rule")
def api_feedback_rule_add():
    """Правило вручную: из замечания, которое сайт счёл слишком частным, или просто так."""
    data = request.get_json(silent=True) or {}
    try:
        rule, tokens = feedback.add_manual_rule(str(data.get("text") or ""), data.get("group") or "all", data.get("mode") or "all",
                                                data.get("item") if isinstance(data.get("item"), str) and data.get("item") else None)
    except ValueError as e:
        return error(str(e))
    except llm_client.LLMError as e:
        return error(str(e), 502)
    out = {"rule": rule}
    if tokens:
        out["usage"] = _spend(tokens, llm_client.fast_model())
    return jsonify(out)


@app.put("/api/feedback/rule/<rule_id>")
def api_feedback_rule_edit(rule_id):
    try:
        ok = feedback.edit_rule(rule_id, (request.get_json(silent=True) or {}).get("text"))
    except ValueError as e:
        return error(str(e))
    return jsonify({"saved": ok}) if ok else error("Правило не найдено.", 404)


@app.delete("/api/feedback/rule/<rule_id>")
def api_feedback_rule_delete(rule_id):
    return jsonify({"deleted": feedback.delete_rule(rule_id)})


@app.post("/api/feedback/<item_id>/approve")
def api_feedback_approve(item_id):
    try:
        return jsonify({"item": feedback.approve(item_id, (request.get_json(silent=True) or {}).get("text"))})
    except ValueError as e:
        return error(str(e))


@app.post("/api/feedback/<item_id>/reject")
def api_feedback_reject(item_id):
    try:
        return jsonify({"item": feedback.reject(item_id)})
    except ValueError as e:
        return error(str(e))


# ---------- Отчёт, проверка качества ----------

@app.get("/api/report")
def api_report():
    days = request.args.get("days", 30, type=int)
    return jsonify({"topics": report.topics(days), "gaps": report.gaps(days)})


@app.post("/api/report/resolve")
def api_report_resolve():
    ids = (request.get_json(silent=True) or {}).get("ids")
    return jsonify({"resolved": report.resolve(ids if isinstance(ids, list) else [])})


@app.post("/api/report/backfill")
def api_report_backfill():
    """Проставляет темы старым обращениям (по 60 за нажатие)."""
    if usage.summary()["limit_reached"]:
        return error("Достигнут лимит токенов. Запросы к модели остановлены.", 429)
    result = report.backfill(60)
    if result["tokens"]["prompt_tokens"]:
        result["usage"] = _spend(result["tokens"], llm_client.fast_model())
    return jsonify(result)


# ---------- Резервные копии, баланс, уведомления ----------

@app.get("/api/backups")
def api_backups():
    return jsonify({"backups": backup.list_backups(), "auto": bool(config.BACKUP_AUTO), "keep": config.BACKUP_KEEP})


@app.post("/api/backups")
def api_backup_create():
    made = backup.create("manual")
    return jsonify({"backup": made, "backups": backup.list_backups()})


@app.get("/api/backups/<name>/download")
def api_backup_download(name):
    try:
        return send_file(backup.path_of(name), as_attachment=True, download_name=name)
    except ValueError as e:
        return error(str(e), 404)


@app.post("/api/backups/<name>/restore")
def api_backup_restore(name):
    try:
        result = backup.restore(name)
    except (ValueError, OSError, zipfile.BadZipFile) as e:
        return error(str(e) if isinstance(e, ValueError) else "Не удалось прочитать копию: " + str(e))
    settings.load()                       # настройки из восстановленного settings.json действуют сразу
    return jsonify({**result, "backups": backup.list_backups()})


@app.delete("/api/backups/<name>")
def api_backup_delete(name):
    try:
        backup.delete(name)
    except ValueError as e:
        return error(str(e), 404)
    return jsonify({"backups": backup.list_backups()})


@app.get("/api/cache/export")
def api_cache_export():
    return Response(backup.export_cache(), mimetype="application/json",
                    headers={"Content-Disposition": "attachment; filename=answers-export.json"})


@app.post("/api/cache/import")
def api_cache_import():
    text = (request.get_json(silent=True) or {}).get("text") or ""
    try:
        added, skipped = backup.import_cache(text)
    except ValueError as e:
        return error(str(e))
    return jsonify({"added": added, "skipped": skipped})


@app.get("/api/balance")
def api_balance():
    return jsonify(balance.status(force=request.args.get("force") == "1"))


@app.get("/api/events")
def api_events():
    items, last = events.since(request.args.get("since", 0, type=int))
    return jsonify({"events": items, "last": last})


@app.get("/api/models")
def api_models():
    """Модели OpenRouter с ценами и рекомендации для выбора в «Настройках»."""
    return jsonify(models.overview(force=request.args.get("force") == "1"))


@app.get("/api/models/providers")
def api_model_providers():
    """Провайдеры выбранной модели: цены, кэш запроса, доступность."""
    try:
        return jsonify({"providers": models.providers(request.args.get("model", ""))})
    except models.ModelsError as e:
        return error(str(e), 502)


@app.post("/api/ticket")
def api_ticket():

    t0 = time.perf_counter()
    data = request.get_json(silent=True) or {}
    raw = (data.get("text") or "").strip()
    images = clean_images(data.get("images"))
    project = data.get("project") if data.get("project") in projects.PROJECTS else ""
    if not raw and not images:
        return error("Вставьте текст обращения.")
    if usage.summary()["limit_reached"]:
        return error("Достигнут лимит токенов. Запросы к модели остановлены.", 429)
    shots = ""
    try:
        if images:   # скриншоты сначала пересказываются текстом, как во вкладке «Чат»
            shots, shot_tokens = llm_client.describe_images(images, raw)
            raw = (raw or "Клиент прислал скриншот без текста.") + "\n\nScreenshot content (read by a vision model):\n" + shots
        answer, tokens = llm_client.ask(ticket.build_messages(raw, project), max_tokens=400)
        if images:
            tokens = {k: tokens[k] + shot_tokens[k] for k in tokens}
    except llm_client.LLMError as e:
        return error(str(e), 502)
    before = usage.summary()["cost_usd"]
    total = usage.add(**tokens)
    history.add(tokens, total["cost_usd"] - before, config.MODEL)
    title, desc = ticket.parse(answer)
    return jsonify({"title": title, "description": desc, "usage": total,
                    "tokens": tokens, "screenshot_text": shots,
                    "seconds": round(time.perf_counter() - t0, 1)})


# ---------- Раздел «Ассистент» ----------

def _count_assistant(tokens):
    before = usage.summary()["cost_usd"]
    total = usage.add(**tokens)
    history.add(tokens, total["cost_usd"] - before, config.ASSISTANT_MODEL or config.MODEL)
    return total


@app.get("/api/assistant")
def api_assistant_view():
    return jsonify(assistant.view(request.args.get("chat")))


@app.post("/api/assistant")
def api_assistant_ask():
    t0 = time.perf_counter()
    data = request.get_json(silent=True) or {}
    text = (data.get("text") or "").strip()
    images = clean_images(data.get("images"))
    if not text and not images:
        return error("Напишите сообщение или приложите скриншот.")
    if usage.summary()["limit_reached"]:
        return error("Достигнут лимит токенов. Запросы к модели остановлены.", 429)
    shots, shot_tokens = "", None
    if images:      # скриншот сначала пересказывается текстом (один раз), потом хранится в сообщении
        try:
            shots, shot_tokens = llm_client.describe_images(images, text, prompt=llm_client.ASSISTANT_VISION_PROMPT, max_tokens=1000)
        except llm_client.LLMError as e:
            return error(str(e), 502)
    try:
        answer, tokens, view = assistant.ask(text, data.get("chat"), photo=shots, allow_lookup=auth_web.is_admin() and config.ASSISTANT_CODE_LOOKUP)
    except llm_client.LLMError as e:
        if shot_tokens:
            _count_assistant(shot_tokens)
        return error(str(e), 502)
    if shot_tokens:
        keys = set(tokens or {}) | set(shot_tokens)
        tokens = {k: (tokens or {}).get(k, 0) + shot_tokens.get(k, 0) for k in keys}
    total = _count_assistant(tokens) if tokens else usage.summary()
    return jsonify({"answer": answer, "tokens": tokens, "usage": total, "chats": view["chats"], "current": view["current"],
                    "looked": view.get("looked", []), "seconds": round(time.perf_counter() - t0, 1)})


@app.post("/api/assistant/chat")
def api_assistant_chat_new():
    return jsonify(assistant.new_chat())


@app.delete("/api/assistant/chat/<chat_id>")
def api_assistant_chat_delete(chat_id):
    return jsonify(assistant.delete(chat_id))


@app.post("/api/assistant/clear")
def api_assistant_clear():
    return jsonify(assistant.clear((request.get_json(silent=True) or {}).get("chat")))


# ---------- Окна чата и email ----------

@app.get("/api/chatlog/<mode>")
def api_chatlog_view(mode):
    if mode not in MODES:
        return error("Неизвестный режим.", 404)
    return jsonify(chat_meta.decorate(chat_log.view(mode, request.args.get("chat"))))


@app.post("/api/chatlog/<mode>/chat")
def api_chatlog_new(mode):
    if mode not in MODES:
        return error("Неизвестный режим.", 404)
    body = request.get_json(silent=True) or {}
    project = body.get("project") if body.get("project") in projects.PROJECTS else ""
    after = body.get("after") if isinstance(body.get("after"), str) else None
    return jsonify(chat_meta.decorate(chat_log.new_chat(mode, project, after)))


@app.delete("/api/chatlog/<mode>/chat/<chat_id>")
def api_chatlog_delete(mode, chat_id):
    if mode not in MODES:
        return error("Неизвестный режим.", 404)
    return jsonify(chat_meta.decorate(chat_log.delete_chat(mode, chat_id)))


@app.put("/api/chatlog/<mode>/chat/<chat_id>")
def api_chatlog_rename(mode, chat_id):
    if mode not in MODES:
        return error("Неизвестный режим.", 404)
    body = request.get_json(silent=True) or {}
    if "project" in body:                      # окно запоминает свой проект; открытое окно не меняется
        if body["project"] not in projects.PROJECTS:
            return error("Неизвестный проект.")
        return jsonify({"saved": chat_log.set_project(mode, chat_id, body["project"])})
    title = str(body.get("title") or "")
    return jsonify(chat_meta.decorate(chat_log.rename_chat(mode, chat_id, title)))


@app.post("/api/chatlog/<mode>/context")
def api_chatlog_context(mode):
    if mode not in MODES:
        return error("Неизвестный режим.", 404)
    body = request.get_json(silent=True) or {}
    count = body.get("count")
    try:
        count = int(count) if count is not None else None
    except (TypeError, ValueError):
        return error("Число ответов должно быть числом.")
    try:
        return jsonify(chat_meta.decorate(chat_log.set_context(mode, body.get("chat"), bool(body.get("on")), count)))
    except ValueError as e:
        return error(str(e), 404)


@app.post("/api/chatlog/<mode>/clear")
def api_chatlog_clear(mode):
    if mode not in MODES:
        return error("Неизвестный режим.", 404)
    chat_id = (request.get_json(silent=True) or {}).get("chat")
    try:
        return jsonify(chat_meta.decorate(chat_log.clear_chat(mode, chat_id)))
    except ValueError as e:
        return error(str(e), 404)


@app.put("/api/chatlog/<mode>/entry/<chat_id>/<entry_id>")
def api_chatlog_entry(mode, chat_id, entry_id):
    """Оператор поправил ответ: в истории остаётся отправленный вариант."""
    if mode not in MODES:
        return error("Неизвестный режим.", 404)
    answer = ((request.get_json(silent=True) or {}).get("answer") or "").strip()
    if not answer:
        return error("Ответ не может быть пустым.")
    return jsonify({"updated": chat_log.update_answer(mode, chat_id, entry_id, answer)})


@app.delete("/api/chatlog/<mode>/entry/<chat_id>/<entry_id>")
def api_chatlog_entry_delete(mode, chat_id, entry_id):
    """Удалить сообщение из окна: оно пропадает и из контекста диалога."""
    if mode not in MODES:
        return error("Неизвестный режим.", 404)
    try:
        return jsonify(chat_meta.decorate(chat_log.delete_entry(mode, chat_id, entry_id)))
    except ValueError as e:
        return error(str(e), 404)


@app.get("/api/cache")
def api_cache_list():
    entries = cache.list_entries(
        group=request.args.get("group") or None,
        mode=request.args.get("mode") or None,
        search=request.args.get("q") or None,
    )
    return jsonify({"entries": entries})


@app.post("/api/cache")
def api_cache_add():
    """Сохранение только по кнопке оператора."""
    data = request.get_json(silent=True) or {}
    mode = data.get("mode")
    project = data.get("project")
    question = (data.get("question") or "").strip()
    answer = (data.get("answer") or "").strip()
    if mode not in MODES or project not in projects.PROJECTS:
        return error("Неизвестный режим или проект.")
    if not question or not answer:
        return error("Нужны и вопрос, и ответ.")
    if config.UNKNOWN_MARK in answer:
        return error(f"Ответ «{config.UNKNOWN_MARK}» сохранять нельзя. Впишите настоящий ответ.")
    entry = cache.add(projects.group_of(project), mode, question, answer)
    _BG.submit(prompt_builder.warm_index)
    return jsonify({"entry": entry})


@app.put("/api/cache/<entry_id>")
def api_cache_update(entry_id):
    data = request.get_json(silent=True) or {}
    entry = cache.update(
        entry_id,
        question=(data.get("question") or "").strip(),
        answer=(data.get("answer") or "").strip(),
    )
    if not entry:
        return error("Запись не найдена.", 404)
    return jsonify({"entry": entry})


@app.delete("/api/cache/<entry_id>")
def api_cache_delete(entry_id):
    return jsonify({"deleted": cache.delete(entry_id)})


@app.post("/api/cache/clear")
def api_cache_clear():
    group = (request.get_json(silent=True) or {}).get("group")
    if group not in projects.GROUPS:
        return error("Выберите группу для очистки.")
    return jsonify({"deleted": cache.clear_group(group)})


# ---------- Обновление программы из архива ----------

def _local_request():
    """Обновление и файлы программы меняет только администратор (роль из серверной сессии)."""
    return auth_web.is_admin()


@app.get("/api/version")
def api_version():
    return jsonify({"version": updater.state()["version"]})


@app.get("/api/update/state")
def api_update_state():
    return jsonify(updater.state())


@app.post("/api/update/config")
def api_update_config():
    """Репозиторий, ветка и ключ GitHub для обновлений. Ключ хранится в .env и наружу не отдаётся."""
    if not _local_request():
        return error("Обновление доступно только с компьютера, где запущен сайт.", 403)
    body = request.get_json(silent=True) or {}
    repo = str(body.get("repo") or "").strip()
    branch = str(body.get("branch") or "main").strip() or "main"
    if repo and not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        return error("Репозиторий пишется как ИМЯ/РЕПО, например 1kdev/AI-Support.")
    try:
        fields = {"UPDATE_REPO": repo, "UPDATE_BRANCH": branch}
        if "auto" in body:
            fields["UPDATE_AUTO"] = bool(body.get("auto"))
        settings.save(fields)
        if str(body.get("token") or "").strip():
            updater.save_token(str(body["token"]))
    except ValueError as e:
        return error(str(e))
    return jsonify(updater.state())


@app.post("/api/update/check")
def api_update_check():
    """Есть ли в репозитории версия новее установленной."""
    if not _local_request():
        return error("Обновление доступно только с компьютера, где запущен сайт.", 403)
    try:
        return jsonify(updater.check_remote())
    except updater.UpdateError as e:
        return error(str(e))


@app.post("/api/update/inspect")
def api_update_inspect():
    """Разбор архива без установки: список файлов и ошибки. Архив: файл (поле file) или ссылка (url)."""
    if not _local_request():
        return error("Обновление доступно только с компьютера, где запущен сайт.", 403)
    try:
        if "file" in request.files:
            return jsonify(updater.inspect(request.files["file"].read()))
        body = request.get_json(silent=True) or {}
        if body.get("remote"):
            return jsonify(updater.inspect_remote())
        url = str(body.get("url") or getattr(config, "UPDATE_URL", "") or "").strip()
        if not url:
            return error("Выберите файл обновления или укажите ссылку.")
        return jsonify(updater.inspect_url(url))
    except updater.UpdateError as e:
        return error(str(e))


@app.post("/api/update/apply")
def api_update_apply():
    """Установка проверенного обновления. Сайт сам перезапустится через секунду."""
    if not _local_request():
        return error("Обновление доступно только с компьютера, где запущен сайт.", 403)
    body = request.get_json(silent=True) or {}
    try:
        result = updater.apply(str(body.get("token") or ""))
    except updater.UpdateError as e:
        return error(str(e))
    except Exception as e:
        return error("Не удалось установить обновление (код %s)." % _log_unexpected(e), 500)
    result["restart"] = os.name != "nt" or True
    updater.restart()
    return jsonify(result)


@app.get("/api/review/download")
def api_review_download():
    """Файл с правилами и оценками: скачать и передать на разбор."""
    if not _local_request():
        return error("Доступно только с компьютера, где запущен сайт.", 403)
    from services import review_export
    return Response(review_export.dumps(), mimetype="application/json",
                    headers={"Content-Disposition": "attachment; filename=ai-support-review.json"})


@app.post("/api/review/upload")
def api_review_upload():
    """Отправить правила и оценки в папку review/ репозитория GitHub одним нажатием."""
    if not _local_request():
        return error("Доступно только с компьютера, где запущен сайт.", 403)
    from services import review_export
    try:
        return jsonify(review_export.upload())
    except review_export.ReviewError as e:
        return error(str(e))


@app.post("/api/review/apply")
def api_review_apply():
    """Установить оптимизированные правила из review/proposed/ репозитория (старые сохраняются в backups/)."""
    if not _local_request():
        return error("Доступно только с компьютера, где запущен сайт.", 403)
    from services import review_export
    try:
        return jsonify(review_export.apply_proposed())
    except review_export.ReviewError as e:
        return error(str(e))


@app.post("/api/rules/audit")
def api_rules_audit():
    """Проверка правил на противоречия, дубли, неверную область и расхождения с базой знаний (ничего не меняет)."""
    from support import rules_audit
    try:
        return jsonify(rules_audit.run())
    except llm_client.LLMError as e:
        return error(str(e), 502)


@app.post("/api/rules/audit/apply")
def api_rules_audit_apply():
    """Удалить выбранные правила и/или перенести их в другую группу."""
    from support import rules_audit
    data = request.get_json(silent=True) or {}
    removed, moved = rules_audit.apply(data.get("remove") or [], data.get("scope") or {})
    return jsonify({"removed": removed, "moved": moved})


def _training_guard():
    if usage.summary()["limit_reached"]:
        return error("Достигнут лимит токенов. Запросы к модели остановлены.", 429)
    return None


@app.post("/api/training/propose")
def api_training_propose():
    """Ваше замечание к ответу тренировки: модель переформулирует его в правило (пока не сохраняет)."""
    from study import training
    data = request.get_json(silent=True) or {}
    comment = " ".join(str(data.get("comment") or "").split())[:900]
    case = training.find_case(str(data.get("chat") or ""), str(data.get("case") or ""))
    if not case:
        return error("Не нашла такой ответ.", 404)
    if len(comment) < 5:
        return error("Напишите замечание.")
    return jsonify(training.propose_rule(case, comment))


@app.post("/api/training/accept")
def api_training_accept():
    """Добавить предложенное правило в rules/learned.md (действует на все следующие ответы)."""
    import uuid
    from support import feedback
    data = request.get_json(silent=True) or {}
    group, mode = str(data.get("group") or "all"), str(data.get("mode") or "all")
    text = " ".join(str(data.get("text") or "").split())[:400]
    if group not in feedback.GROUPS or mode not in feedback.MODES or len(text) < 12:
        return error("Некорректное правило.")
    if feedback._is_duplicate(text, group, mode):
        return jsonify({"ok": True, "duplicate": True})
    feedback.add_rule(group, mode, text, uuid.uuid4().hex[:8])
    return jsonify({"ok": True})


@app.get("/api/training/projects")
def api_training_projects():
    from study import training
    return jsonify({"projects": training.project_info()})


@app.get("/api/training/chats")
def api_training_chats():
    from study import training
    return jsonify({"chats": training.list_chats()})


@app.post("/api/training/chats")
def api_training_chat_new():
    from study import training
    data = request.get_json(silent=True) or {}
    chosen = [str(x) for x in (data.get("projects") or []) if isinstance(x, str)]
    return jsonify({"id": training.new_chat(chosen)})


@app.delete("/api/training/chats")
def api_training_chats_clear():
    from study import training
    try:
        training.clear_chats()
    except ValueError as e:
        return error(str(e), 409)
    return jsonify({"ok": True})


@app.get("/api/training/chats/<chat_id>")
def api_training_chat(chat_id):
    from study import training
    chat = training.get_chat(chat_id)
    return jsonify(chat) if chat else error("Такого чата нет.", 404)


@app.delete("/api/training/chats/<chat_id>")
def api_training_chat_delete(chat_id):
    from study import training
    try:
        if not training.delete_chat(chat_id):
            return error("Такого чата нет.", 404)
    except ValueError as e:
        return error(str(e), 409)
    return jsonify({"ok": True})


@app.post("/api/training/chats/<chat_id>/<action>")
def api_training_chat_action(chat_id, action):
    """next: модель задаёт вопросы; ask: вопрос пишете вы; correct: ваша правка к последнему ответу; compress: сжать историю."""
    from study import training
    blocked = _training_guard()
    if blocked:
        return blocked
    data = request.get_json(silent=True) or {}
    text = " ".join(str(data.get("text") or "").split())[:1500]
    try:
        if action == "compress":
            return jsonify({"compressed": training.compress(chat_id)})
        if action == "next":
            training.start_job(chat_id, "next", n=data.get("n", 1), focus=str(data.get("focus") or ""))
        elif action in ("ask", "correct"):
            if len(text) < 2:
                return error("Напишите сообщение.")
            training.start_job(chat_id, action, text=text, project=str(data.get("project") or ""))
        else:
            return error("Неизвестное действие.", 404)
    except ValueError as e:
        return error(str(e), 409)
    except llm_client.LLMError as e:
        return error(str(e), 502)
    return jsonify({"ok": True})


@app.post("/api/update/rollback")
def api_update_rollback():
    if not _local_request():
        return error("Обновление доступно только с компьютера, где запущен сайт.", 403)
    body = request.get_json(silent=True) or {}
    try:
        result = updater.rollback(str(body.get("name") or "") or None)
    except updater.UpdateError as e:
        return error(str(e))
    except Exception as e:
        return error("Не удалось откатить (код %s)." % _log_unexpected(e), 500)
    updater.restart()
    return jsonify(result)


@app.post("/api/cache-test")
def api_cache_test():
    """Живая проверка кэша запроса: два одинаковых запроса к основной модели (доли цента)."""
    try:
        result = llm_client.cache_probe()
    except llm_client.LLMError as e:
        return error(str(e), 502)
    tokens = result.pop("tokens")
    result["usage"] = _spend(tokens, config.MODEL)
    return jsonify(result)


@app.get("/api/cache-advice")
def api_cache_advice():
    """Умеет ли выбранная модель и провайдер кэш запроса (по данным OpenRouter). Может занять секунду: идёт запрос в сеть."""
    status, text = llm_client.cache_advice(config.MODEL, getattr(config, "PROVIDER", ""))
    return jsonify({"status": status, "text": text, "model": config.MODEL})


@app.get("/api/settings")
def api_settings_get():
    return jsonify(settings.current())


@app.post("/api/settings")
def api_settings_save():
    try:
        settings.save(request.get_json(silent=True) or {})
    except ValueError as e:
        return error(str(e))
    telegram_bot.start(app)   # если только что вписали токен Telegram-бота, бот запускается сразу
    return jsonify(settings.current())


@app.get("/api/telegram/status")
def api_telegram_status():
    return jsonify({k: v for k, v in telegram_bot.status.items() if k != "proxy"})


@app.post("/api/telegram/diagnose")
def api_telegram_diagnose():
    return jsonify({"lines": telegram_bot.diagnose()})


@app.get("/api/files")
def api_files():
    """Список текстов (правила, базы знаний, примеры) для редактора в настройках."""
    files = prompt_builder.editable_files()
    return jsonify({"files": [{"name": n, "label": label} for n, label in files.items()]})


@app.get("/api/file")
def api_file_get():
    name = request.args.get("name")
    if name not in prompt_builder.editable_files():
        return error("Этот файл нельзя открыть.", 404)
    path = config.BASE_DIR / name
    text = path.read_text(encoding="utf-8") if path.exists() else ""
    return jsonify({"name": name, "text": text})


@app.put("/api/file")
def api_file_save():
    data = request.get_json(silent=True) or {}
    name = data.get("name")
    if name not in prompt_builder.editable_files():
        return error("Этот файл нельзя менять.", 404)
    if name == "projects.json":                # проекты проверяются до записи: ошибка в файле не должна сломать сайт
        try:
            projects.parse(data.get("text") or "")
        except projects.ProjectsError as e:
            return error(f"Проекты не сохранены: {e}")
    (config.BASE_DIR / name).write_text(data.get("text") or "", encoding="utf-8")
    if name == "projects.json":
        projects.refresh()
    _BG.submit(prompt_builder.warm_index)     # новые и изменённые тексты индексируются сразу, а не в первом вопросе после правки
    if name.startswith("kb/"):
        _BG.submit(stale.scan)                # база знаний изменилась: ищем сохранённые ответы, которые могли устареть
    return jsonify({"saved": True})


@app.post("/api/usage/reset")
def api_usage_reset():
    return jsonify({"usage": usage.reset()})


@app.get("/api/usage/history")
def api_usage_history():
    """Все запросы к модели (время, токены, стоимость) для графика. Хранится в файле, переживает перезапуск."""
    return jsonify({"entries": history.load()})


@app.post("/api/usage/history/clear")
def api_usage_history_clear():
    history.clear()
    return jsonify({"entries": []})


@app.get("/api/openrouter/key")
def api_openrouter_key():
    """Расход по ключу прямо из OpenRouter: сегодня, неделя, месяц, всего, остаток лимита."""
    try:
        return jsonify(openrouter_stats.key_info())
    except openrouter_stats.ORError as e:
        return error(str(e), 502)


@app.get("/api/openrouter/activity")
def api_openrouter_activity():
    """Расход по дням за 30 дней из OpenRouter (нужен management-ключ)."""
    try:
        return jsonify({"days": openrouter_stats.activity()})
    except openrouter_stats.ORError as e:
        return error(str(e), 502)


def _log_unexpected(e):
    """Полная ошибка уходит в лог сервера, клиенту — только короткий код для поиска в логе."""
    error_id = uuid.uuid4().hex[:8]
    app.logger.exception("error_id=%s: %s", error_id, e)
    return error_id


@app.errorhandler(Exception)
def handle_unexpected(e):
    """Любая непредвиденная ошибка: понятный ответ вместо падения."""
    if isinstance(e, HTTPException):            # 404, 405 и т.п. остаются сами собой, а не превращаются в «внутреннюю ошибку»
        return (jsonify({"error": e.description}), e.code) if request.path.startswith("/api/") else e
    error_id = _log_unexpected(e)
    if request.path.startswith("/api/"):
        return error(f"Внутренняя ошибка сервера (код {error_id}). Подробности — в логе сервера.", 500)
    return f"Ошибка сервера (код {error_id}).", 500


# ---------- Команды в терминале сервера ----------

def restart_server():
    """Запускает сервер заново той же командой, которой он был запущен."""
    print("Перезапуск сервера…", flush=True)
    args = [sys.executable] + sys.argv
    if os.name == "nt":          # на Windows execv ненадёжен: стартуем новый процесс и выходим
        subprocess.Popen(args)
        os._exit(0)
    os.execv(sys.executable, args)


CONSOLE_HELP = ("Команды: restart (перезапуск), stop (остановка), help (эта подсказка).")


def console_loop():
    """Читает команды из терминала, где запущен сервер. Если ввода нет (фоновый запуск), тихо завершается."""
    while True:
        try:
            line = input()
        except (EOFError, KeyboardInterrupt, OSError):
            return
        cmd = line.strip().lower()
        if cmd in ("restart", "r", "рестарт"):
            restart_server()
        elif cmd in ("stop", "quit", "exit", "q"):
            print("Сервер остановлен.", flush=True)
            os._exit(0)
        elif cmd in ("help", "?", "h"):
            print(CONSOLE_HELP, flush=True)
        elif cmd:
            print(f"Неизвестная команда «{cmd}». {CONSOLE_HELP}", flush=True)


if __name__ == "__main__":
    print(f"Откройте в браузере: http://{config.HOST}:{config.PORT}")
    telegram_bot.start(app, verbose=True)   # Telegram-бот, если задан его токен (см. README)
    jobs.start()              # суточная резервная копия и проверка баланса
    if sys.stdin and sys.stdin.isatty():
        print(CONSOLE_HELP, flush=True)
        threading.Thread(target=console_loop, daemon=True).start()
    app.run(host=os.getenv("AICHAT_HOST", config.HOST), port=int(os.getenv("AICHAT_PORT", config.PORT)), debug=False, threaded=True)