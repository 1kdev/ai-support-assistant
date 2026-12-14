"""Поиск по смыслу (эмбеддинги): выбирает из базы знаний и шаблонов только то,
что подходит к вопросу клиента, чтобы не отправлять модели всю базу целиком.

Как это работает:
1. База знаний режется на статьи (split_kb), шаблоны уже идут по одному.
2. Для каждого куска один раз считается вектор (эмбеддинг) и кладётся в kb_index.json.
   Если текст изменили, вектор пересчитывается только для изменённых кусков.
3. Для вопроса клиента считается такой же вектор, и выбираются самые близкие куски.

Если поиск по какой-то причине не сработал, вызывающий код отправляет базу целиком,
как раньше. Качество от сбоя не страдает, просто запрос выходит дороже.
"""
import hashlib
import json
import math
import os
import re
import threading
from collections import OrderedDict

import openai

try:
    import numpy as np          # косинусная близость на тысячах векторов по 1024 числа считается в C, а не в цикле Python
except ImportError:             # без numpy поиск работает, но медленнее
    np = None

import config

INDEX_FILE = config.DATA_DIR / "kb_index.json"
_lock = threading.Lock()        # защищает только словарь векторов и файл индекса; запросы в сеть идут БЕЗ этой блокировки
_qlock = threading.Lock()
_qcache = OrderedDict()         # вектор вопроса по его тексту: один и тот же вопрос в кэше ответов и в поиске считается один раз
QCACHE_MAX = 64
_np_vectors = {}                # ключ текста -> вектор как массив numpy (собирается один раз)
_matrices = OrderedDict()       # набор ключей -> готовая матрица: одинаковый набор статей и шаблонов не пересобирается
MATRICES_MAX = 8
_client = None
_index = None            # {"model": ..., "dims": ..., "vectors": {хэш текста: вектор}}

ALWAYS_MARK = "(всегда)"
HEADING = re.compile(r"^ЗАГОЛОВОК(?: \(всегда\))?:")


class SearchError(Exception):
    pass


# ---------- Нарезка базы знаний ----------

def split_kb(text):
    """Режет базу знаний на статьи. Возвращает список словарей:
    {"section": раздел, "text": текст статьи, "always": всегда ли отправлять}.

    Понимает два вида разметки:
    - статьи начинаются со строки «ЗАГОЛОВОК: ...» (kb/nestly.md).
      «ЗАГОЛОВОК (всегда): ...» означает, что статья отправляется при любом вопросе;
    - разделы начинаются с «## Название», статьи внутри них с «### Название» (kb/apps.md).
    """
    lines = text.split("\n")
    by_heading = any(HEADING.match(line) for line in lines)
    chunks, current, section = [], [], ""

    def flush():
        body = "\n".join(current).strip()
        if body:
            first = body.split("\n", 1)[0]
            always = not chunks and not _is_start(first, by_heading) or ALWAYS_MARK in first
            chunks.extend(_split_long(section, body, always))
        current.clear()

    for line in lines:
        if not by_heading and line.startswith("## "):
            flush()
            section = line[3:].strip()
            continue
        if _is_start(line, by_heading):
            flush()
        current.append(line)
    flush()
    return chunks


def _is_start(line, by_heading):
    return bool(HEADING.match(line)) if by_heading else line.startswith("### ")


def _split_long(section, body, always):
    """Слишком длинную статью делит на части по строкам, повторяя заголовок."""
    if len(body) <= config.KB_CHUNK_MAX or always:
        return [{"section": section, "text": body, "always": always}]
    title, parts, part, size = body.split("\n", 1)[0], [], [], 0
    for line in body.split("\n"):
        if size + len(line) > config.KB_CHUNK_MAX and part:
            parts.append(part)
            part, size = [title + " (продолжение)"], len(title)
        part.append(line)
        size += len(line) + 1
    parts.append(part)
    return [{"section": section, "text": "\n".join(p), "always": False} for p in parts]


# ---------- Векторы ----------

def _load_index():
    global _index
    if _index is None:
        _index = {"model": config.EMBED_MODEL, "dims": config.EMBED_DIMS, "vectors": {}}
        if INDEX_FILE.exists():
            try:
                with open(INDEX_FILE, encoding="utf-8") as f:
                    saved = json.load(f)
                # сменили модель или размер вектора: старые векторы не годятся
                if saved.get("model") == config.EMBED_MODEL and saved.get("dims") == config.EMBED_DIMS:
                    _index = saved
            except ValueError:
                pass   # испорченный файл просто пересчитается
    return _index


def _save_index():
    tmp = str(INDEX_FILE) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(_index, f)
    os.replace(tmp, INDEX_FILE)


def _embed(texts, stats):
    """Запрашивает векторы у OpenRouter. Вектор укорачивается и нормируется."""
    if not config.API_KEY:
        raise SearchError("нет ключа API")
    client = _get_client()
    vectors = []
    for start in range(0, len(texts), 16):
        batch = [t[: config.EMBED_TEXT_MAX] for t in texts[start:start + 16]]
        try:
            if len(batch) == 1:
                result = _embed_hedged(client, batch)      # вектор вопроса: ответ ждёт его, поэтому с подстраховкой от «зависших» запросов
            else:
                result = client.embeddings.create(model=config.EMBED_MODEL, input=batch, encoding_format="float")
        except openai.OpenAIError as e:
            raise SearchError(str(e))
        if not getattr(result, "data", None) or len(result.data) != len(batch):
            raise SearchError("OpenRouter не вернул векторы")
        for item in sorted(result.data, key=lambda d: d.index):
            vector = list(item.embedding)[: config.EMBED_DIMS]
            norm = math.sqrt(sum(x * x for x in vector)) or 1.0
            vectors.append([round(x / norm, 5) for x in vector])
        u = getattr(result, "usage", None)
        stats["prompt_tokens"] += getattr(u, "prompt_tokens", 0) or 0
        stats["cost"] += float(getattr(u, "cost", 0) or 0)
    return vectors


def _embed_hedged(client, batch):
    """Запрос вектора вопроса с подстраховкой. У OpenRouter эмбеддинги обычно отвечают за 0,7-1 с, но иногда запрос висит
    12-22 секунды (измерено). Поэтому: нет ответа за 1,2 с — параллельно уходит второй такой же запрос, нет за 3,5 с — третий;
    берётся первый успешный. Дольше 7 секунд не ждём: тогда поиск переходит на подбор по словам (prompt_builder.rank_knowledge)."""
    import time as _t
    from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
    quick = client.with_options(timeout=7, max_retries=0)
    call = lambda: quick.embeddings.create(model=config.EMBED_MODEL, input=batch, encoding_format="float")
    retryable = (openai.APITimeoutError, openai.APIConnectionError, openai.InternalServerError, openai.RateLimitError)
    pool = ThreadPoolExecutor(max_workers=3)
    start, pending, error = _t.monotonic(), [], None
    try:
        pending.append(pool.submit(call))
        for checkpoint in (1.2, 3.5, 7.0):
            while pending:
                done, _ = wait(pending, timeout=max(0.0, checkpoint - (_t.monotonic() - start)), return_when=FIRST_COMPLETED)
                if not done:
                    break                                   # дошли до отметки времени без ответа
                for f in done:
                    pending.remove(f)
                    if f.exception() is None:
                        return f.result()
                    error = f.exception()
                    if not isinstance(error, retryable):
                        raise error                         # ключ, баланс и т.п.: повтор не поможет
            if checkpoint < 7.0:
                pending.append(pool.submit(call))           # подстраховка: ещё один такой же запрос
        if error is not None:
            raise error
        raise SearchError("эмбеддинги не ответили за 7 секунд")
    finally:
        pool.shutdown(wait=False)                           # зависшие запросы досчитаются в фоне, ответ их не ждёт


def _get_client():
    """Один клиент на все запросы: соединение с OpenRouter переиспользуется (без нового TLS-рукопожатия)."""
    global _client
    sig = (config.API_KEY, config.BASE_URL)
    with _qlock:
        if _client is None or _client[0] != sig:
            _client = (sig, openai.OpenAI(api_key=config.API_KEY, base_url=config.BASE_URL,
                                          timeout=config.REQUEST_TIMEOUT))
        return _client[1]


def _key(text):
    return hashlib.sha1(text.encode("utf-8")).hexdigest()


def _query_vector(question, stats):
    """Вектор вопроса. Повторный вопрос (кэш ответов, затем поиск по базе) берётся из памяти без запроса в сеть."""
    text = config.EMBED_QUERY_PREFIX + question
    with _qlock:
        if text in _qcache:
            _qcache.move_to_end(text)
            return _qcache[text]
    vector = _embed([text], stats)[0]
    with _qlock:
        _qcache[text] = vector
        while len(_qcache) > QCACHE_MAX:
            _qcache.popitem(last=False)
    return vector


def prefetch(questions):
    """Считает векторы вопросов заранее, пока оператор ещё не нажал «Ответить» (вставил текст и смотрит на него).
    Потом поиск берёт их из памяти, и ответ начинается на 1-3 секунды раньше."""
    for q in questions:
        if q and q.strip():
            try:
                _query_vector(q, {"prompt_tokens": 0, "cost": 0.0})
            except SearchError:
                return


def _scores(query, keys, vectors):
    """Близость вопроса к каждому тексту (векторы нормированы, поэтому это скалярное произведение)."""
    if np is None:
        return [sum(a * b for a, b in zip(query, v)) for v in vectors]
    token = hash(tuple(keys))
    with _qlock:
        matrix = _matrices.get(token)
        if matrix is not None:
            _matrices.move_to_end(token)
    if matrix is None:
        rows = []
        for k, v in zip(keys, vectors):
            arr = _np_vectors.get(k)
            if arr is None:
                arr = _np_vectors[k] = np.asarray(v, dtype=np.float32)
            rows.append(arr)
        matrix = np.vstack(rows) if rows else np.zeros((0, len(query)), dtype=np.float32)
        with _qlock:
            _matrices[token] = matrix
            while len(_matrices) > MATRICES_MAX:
                _matrices.popitem(last=False)
    with np.errstate(all="ignore"):               # на macOS Accelerate даёт ложные предупреждения при верном результате
        return (matrix @ np.asarray(query, dtype=np.float32)).tolist()


def rank(question, texts):
    """Оценивает, насколько каждый текст подходит к вопросу.

    Возвращает (список оценок в том же порядке, расход: токены и стоимость).
    При сбое бросает SearchError.
    """
    stats = {"prompt_tokens": 0, "cost": 0.0}
    keys = [_key(t) for t in texts]
    with _lock:
        known = _load_index()["vectors"]
        missing = {k: t for k, t in zip(keys, texts) if k not in known}
    if missing:
        # Новые или изменённые тексты: векторы считаются в сети, а блокировка не держится, чтобы параллельные
        # запросы не ждали друг друга. Если два запроса посчитают одно и то же, лишнее просто перезапишется.
        new = _embed(list(missing.values()), stats)
        with _lock:
            index = _load_index()
            index["vectors"].update(zip(missing.keys(), new))
            _save_index()
    query = _query_vector(question, stats)           # тоже вне блокировки
    with _lock:
        known = _load_index()["vectors"]
        vectors = [known[k] for k in keys]
    return _scores(query, keys, vectors), stats


def vectors_for(texts):
    """Векторы текстов из индекса; недостающие досчитываются в сети (вне блокировки). Возвращает (векторы, расход)."""
    stats = {"prompt_tokens": 0, "cost": 0.0}
    keys = [_key(t) for t in texts]
    with _lock:
        known = _load_index()["vectors"]
        missing = {k: t for k, t in zip(keys, texts) if k not in known}
    if missing:
        new = _embed(list(missing.values()), stats)
        with _lock:
            index = _load_index()
            index["vectors"].update(zip(missing.keys(), new))
            _save_index()
    with _lock:
        known = _load_index()["vectors"]
        return [known[k] for k in keys], stats


def cross_scores(texts_a, texts_b):
    """Матрица близости по смыслу: строка i, столбец j = близость texts_a[i] к texts_b[j]. Возвращает (матрица, расход)."""
    va, s1 = vectors_for(texts_a)
    vb, s2 = vectors_for(texts_b)
    stats = {"prompt_tokens": s1["prompt_tokens"] + s2["prompt_tokens"], "cost": s1["cost"] + s2["cost"]}
    if np is None:
        return [[sum(x * y for x, y in zip(a, b)) for b in vb] for a in va], stats
    with np.errstate(all="ignore"):
        return (np.asarray(va, dtype=np.float32) @ np.asarray(vb, dtype=np.float32).T).tolist(), stats


def similarity(a, b):
    """Близость двух текстов по смыслу (0..1) и расход на запрос. При сбое бросает SearchError."""
    stats = {"prompt_tokens": 0, "cost": 0.0}
    va, vb = _embed([a[: config.EMBED_TEXT_MAX], b[: config.EMBED_TEXT_MAX]], stats)
    return sum(x * y for x, y in zip(va, vb)), stats


def top(scores, count):
    """Номера count лучших оценок."""
    order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
    return order[:count]
