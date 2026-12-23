"""Search by meaning (embeddings): picks from the knowledge base and templates only what
fits the client question, so the whole base is not sent to the model.

How it works:
1. The knowledge base is cut into articles (split_kb); templates already come one by one.
2. For each piece a vector (embedding) is computed once and stored in kb_index.json.
   If the text changed, the vector is recomputed only for the changed pieces.
3. The same kind of vector is computed for the client question, and the closest pieces are chosen.

If the search fails for some reason, the calling code sends the whole base,
as before. Quality does not suffer from the failure, the request just costs more.
"""
import hashlib
import json
import logging
import math
import os
import re
import threading
import time
from collections import OrderedDict

import openai

try:
    import numpy as np          # cosine similarity over thousands of 1024-number vectors is computed in C, not in a Python loop
except ImportError:             # without numpy the search works, but slower
    np = None

import config
from services import events, routing

log = logging.getLogger("kb_search")
INDEX_FILE = config.DATA_DIR / "kb_index.json"
_lock = threading.Lock()        # protects only the vector dict and the index file; network requests run WITHOUT this lock
_qlock = threading.Lock()
_qcache = OrderedDict()         # question vector by its text: the same question in the answer cache and in the search is computed once
QCACHE_MAX = 64
_np_vectors = {}                # text key -> vector as a numpy array (built once)
_matrices = OrderedDict()       # set of keys -> ready matrix: an identical set of articles and templates is not rebuilt
MATRICES_MAX = 8
_client = None
_index = None            # {"model": ..., "dims": ..., "vectors": {text hash: vector}}

# Article-heading format of the knowledge base: "TITLE: ..." and "TITLE (always): ...".
# The older Russian spelling ("ЗАГОЛОВОК" / "(всегда)") is still recognised so existing knowledge-base files keep working.
ALWAYS_MARKS = ("(always)", "(всегда)")
HEADING = re.compile(r"^(?:TITLE|ЗАГОЛОВОК)(?: \((?:always|всегда)\))?:")


class SearchError(Exception):
    pass


# ---------- Cutting the knowledge base ----------

def split_kb(text):
    """Cuts the knowledge base into articles. Returns a list of dicts:
    {"section": section, "text": article text, "always": whether to always send it}.

    Understands two kinds of markup:
    - articles start with a line "TITLE: ..." (older files: "ЗАГОЛОВОК: ...").
      "TITLE (always): ..." means the article is sent for any question;
    - sections start with "## Name", articles inside them with "### Name" (kb/apps.md).
    """
    lines = text.split("\n")
    by_heading = any(HEADING.match(line) for line in lines)
    chunks, current, section = [], [], ""

    def flush():
        body = "\n".join(current).strip()
        if body:
            first = body.split("\n", 1)[0]
            always = not chunks and not _is_start(first, by_heading) or any(m in first for m in ALWAYS_MARKS)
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
    """Splits a too-long article into parts by lines, repeating the heading."""
    if len(body) <= config.KB_CHUNK_MAX or always:
        return [{"section": section, "text": body, "always": always}]
    title, parts, part, size = body.split("\n", 1)[0], [], [], 0
    for line in body.split("\n"):
        if size + len(line) > config.KB_CHUNK_MAX and part:
            parts.append(part)
            part, size = [title + " (continued)"], len(title)
        part.append(line)
        size += len(line) + 1
    parts.append(part)
    return [{"section": section, "text": "\n".join(p), "always": False} for p in parts]


# ---------- Vectors ----------

def _load_index():
    global _index
    if _index is None:
        _index = {"model": config.EMBED_MODEL, "dims": config.EMBED_DIMS, "vectors": {}}
        if INDEX_FILE.exists():
            try:
                with open(INDEX_FILE, encoding="utf-8") as f:
                    saved = json.load(f)
                # the model or the vector size changed: the old vectors are no good
                if saved.get("model") == config.EMBED_MODEL and saved.get("dims") == config.EMBED_DIMS:
                    _index = saved
            except ValueError:
                pass   # a corrupted file is simply recomputed
    return _index


def _save_index():
    tmp = str(INDEX_FILE) + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(_index, f)
    os.replace(tmp, INDEX_FILE)


def _embed(texts, stats):
    """Requests vectors from OpenRouter. The vector is truncated and normalised."""
    if not config.API_KEY:
        raise SearchError("no API key")
    client = _get_client()
    vectors = []
    for start in range(0, len(texts), 16):
        batch = [t[: config.EMBED_TEXT_MAX] for t in texts[start:start + 16]]
        try:
            if len(batch) == 1:
                result = _embed_hedged(client, batch)      # question vector: the answer waits for it, hence the safeguard against "hung" requests
            else:
                result = _embed_batch(client, batch)
        except openai.OpenAIError as e:
            raise SearchError(str(e))
        if not getattr(result, "data", None) or len(result.data) != len(batch):
            raise SearchError("OpenRouter returned no vectors")
        for item in sorted(result.data, key=lambda d: d.index):
            vector = list(item.embedding)[: config.EMBED_DIMS]
            norm = math.sqrt(sum(x * x for x in vector)) or 1.0
            vectors.append([round(x / norm, 5) for x in vector])
        u = getattr(result, "usage", None)
        stats["prompt_tokens"] += getattr(u, "prompt_tokens", 0) or 0
        stats["cost"] += float(getattr(u, "cost", 0) or 0)
    return vectors


RETRYABLE = (openai.APITimeoutError, openai.APIConnectionError, openai.InternalServerError, openai.RateLimitError, SearchError)
_took = {}               # provider -> how many seconds it usually takes (smoothed); not measured yet: 0, so that it gets a try
_told = [0.0]


def _order():
    """Embedding providers in the order they are asked: working and fast ones first. Empty: the list is not loaded, OpenRouter chooses."""
    model = config.EMBED_MODEL
    bad = set(routing.down(model))
    known = [r for r in routing.rows(model) if r["slug"] not in bad]
    return [r["slug"] for r in sorted(known, key=lambda r: (r["trouble"], _took.get(r["slug"], 0.0)))]


def _route(order, tried):
    """Who gets the next request: the next one in the list, past those already tried. Returns (provider, request parameters)."""
    code = next((c for c in order if c not in tried), "")
    skip = sorted(set(tried) | set(routing.down(config.EMBED_MODEL)))
    if not code:
        return "", {}
    return code, {"provider": {"order": [code], "allow_fallbacks": True, **({"ignore": skip} if skip else {})}}


def _create(client, batch, extra):
    result = client.embeddings.create(model=config.EMBED_MODEL, input=batch, encoding_format="float", extra_body=extra)
    if not getattr(result, "data", None):
        raise SearchError("OpenRouter returned no vectors")          # a provider failure inside a "successful" response
    return result


def _measure(code, seconds):
    if code:
        _took[code] = seconds if code not in _took else 0.7 * _took[code] + 0.3 * seconds


def _switched(codes, now):
    """These providers are failing: we go on without them. A notification at most once every 10 minutes."""
    model = config.EMBED_MODEL
    out = [routing.title(model, c) for c in codes if routing.mark_down(model, c)]
    if not out:
        return
    old, new = ", ".join(out), routing.title(model, now) if now else ""
    log.warning("Knowledge-base search: %s not answering, moved to %s", old, new or "another provider")
    if time.time() - _told[0] > 600:
        _told[0] = time.time()
        if new:
            events.push("Knowledge-base search: {old} is not answering, switched to {new}.", {"settings": "model"}, "warn", old=old, new=new)
        else:
            events.push("Knowledge-base search: {old} is not answering. The next request goes to another provider.", {"settings": "model"}, "warn", old=old)


def _embed_batch(client, batch):
    """Many texts at once (the knowledge-base index). An error: one more attempt at another provider."""
    order, tried = _order(), []
    for last in (False, True):
        code, extra = _route(order, tried)
        try:
            result = _create(client, batch, extra)
        except RETRYABLE:
            if last:
                raise
            tried.append(code)
            continue
        if tried and tried[0]:
            _switched(tried, code)
        return result


def _embed_hedged(client, batch):
    """Requests the question vector with a safeguard. Embeddings usually answer in 0.7-1 s, but sometimes a request hangs for 12-22 seconds (measured).
    So: an error or no answer within 1.2 s - a second request is sent, none within 2.5 s - a third, each to a DIFFERENT provider:
    if the provider itself is failing, asking it again would not help. The first successful one is used. We do not wait longer than
    EMBED_WAIT seconds: then the search falls back to word matching (prompt_builder.rank_knowledge)."""
    from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
    limit = config.EMBED_WAIT
    quick = client.with_options(timeout=limit, max_retries=0)
    order, tried, failed = _order(), [], []
    pool = ThreadPoolExecutor(max_workers=3)
    start, pending, error = time.monotonic(), {}, None
    clock = lambda: time.monotonic() - start

    def launch():
        code, extra = _route(order, tried)
        tried.append(code)
        pending[pool.submit(_create, quick, batch, extra)] = (code, clock())
    try:
        launch()
        while True:
            more = len(tried) < 3
            until = limit * (0.3, 0.625)[len(tried) - 1] if more else limit
            done, _ = wait(pending, timeout=max(0.0, until - clock()), return_when=FIRST_COMPLETED)
            for f in done:
                code, sent = pending.pop(f)
                if f.exception() is None:
                    _measure(code, clock() - sent)
                    for slow, since in pending.values():      # those that were overtaken: next time we do not start with them
                        _measure(slow, clock() - since)
                    _switched(failed, code)
                    return f.result()
                error = f.exception()
                if not isinstance(error, RETRYABLE):
                    raise error                               # key, balance, etc.: a retry will not help
                if isinstance(error, openai.APITimeoutError) or not isinstance(error, openai.APIConnectionError):
                    failed.append(code)                       # no connection to OpenRouter itself: not the provider's fault
            if more and clock() < limit:
                launch()                                      # an error or the waiting time is over: on to another provider
            elif not pending or clock() >= limit:
                break
        # the last request may simply have run out of time: failing are those that stayed silent for at least half of the limit
        _switched(failed + [code for code, since in pending.values() if clock() - since >= limit / 2], "")
        reason = f"embeddings did not answer within {limit:g} s" if pending or error is None else str(error)
        log.warning("Knowledge-base search failed (%s), tried: %s", reason[:200], ", ".join(c or "auto" for c in tried))
        raise SearchError(reason)
    finally:
        pool.shutdown(wait=False)                             # hung requests finish in the background, the answer does not wait for them


def _get_client():
    """One client for all requests: the OpenRouter connection is reused (no new TLS handshake)."""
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
    """Question vector. A repeated question (answer cache, then knowledge-base search) is taken from memory without a network request."""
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
    """Computes question vectors in advance, while the operator has not yet pressed "Reply" (pasted the text and is looking at it).
    Later the search takes them from memory and the answer starts 1-3 seconds earlier."""
    for q in questions:
        if q and q.strip():
            try:
                _query_vector(q, {"prompt_tokens": 0, "cost": 0.0})
            except SearchError:
                return


def _scores(query, keys, vectors):
    """Closeness of the question to each text (vectors are normalised, so this is the dot product)."""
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
    with np.errstate(all="ignore"):               # on macOS, Accelerate gives false warnings while the result is correct
        return (matrix @ np.asarray(query, dtype=np.float32)).tolist()


def indexed(texts):
    """Those of the texts whose vector is already computed (no network request)."""
    with _lock:
        known = _load_index()["vectors"]
        return [t for t in texts if _key(t) in known]


def indexed_scores(texts, others):
    """For every text, its closeness to the most similar of `others`. Uses ready vectors only, no network: {text: score}."""
    with _lock:
        known = _load_index()["vectors"]
        left = [(t, known[_key(t)]) for t in texts if _key(t) in known]
        right = [known[_key(t)] for t in others if _key(t) in known]
    if not left or not right:
        return {}
    if np is None:
        return {t: max(sum(a * b for a, b in zip(v, r)) for r in right) for t, v in left}
    with np.errstate(all="ignore"):
        best = (np.asarray([v for _, v in left], dtype=np.float32) @ np.asarray(right, dtype=np.float32).T).max(axis=1)
    return {t: float(s) for (t, _), s in zip(left, best)}


def rank(question, texts):
    """Estimates how well each text fits the question.

    Returns (list of scores in the same order, usage: tokens and cost).
    Raises SearchError on failure.
    """
    stats = {"prompt_tokens": 0, "cost": 0.0}
    keys = [_key(t) for t in texts]
    with _lock:
        known = _load_index()["vectors"]
        missing = {k: t for k, t in zip(keys, texts) if k not in known}
    if missing:
        # New or changed texts: vectors are computed over the network without holding the lock, so parallel
        # requests do not wait for each other. If two requests compute the same thing, the extra is simply overwritten.
        new = _embed(list(missing.values()), stats)
        with _lock:
            index = _load_index()
            index["vectors"].update(zip(missing.keys(), new))
            _save_index()
    query = _query_vector(question, stats)           # also outside the lock
    with _lock:
        known = _load_index()["vectors"]
        vectors = [known[k] for k in keys]
    return _scores(query, keys, vectors), stats


def vectors_for(texts):
    """Text vectors from the index; missing ones are computed over the network (outside the lock). Returns (vectors, usage)."""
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
    """Similarity matrix by meaning: row i, column j = closeness of texts_a[i] to texts_b[j]. Returns (matrix, usage)."""
    va, s1 = vectors_for(texts_a)
    vb, s2 = vectors_for(texts_b)
    stats = {"prompt_tokens": s1["prompt_tokens"] + s2["prompt_tokens"], "cost": s1["cost"] + s2["cost"]}
    if np is None:
        return [[sum(x * y for x, y in zip(a, b)) for b in vb] for a in va], stats
    with np.errstate(all="ignore"):
        return (np.asarray(va, dtype=np.float32) @ np.asarray(vb, dtype=np.float32).T).tolist(), stats


def similarity(a, b):
    """Closeness of two texts by meaning (0..1) and the request usage. Raises SearchError on failure."""
    stats = {"prompt_tokens": 0, "cost": 0.0}
    va, vb = _embed([a[: config.EMBED_TEXT_MAX], b[: config.EMBED_TEXT_MAX]], stats)
    return sum(x * y for x, y in zip(va, vb)), stats


def top(scores, count):
    """Indexes of the `count` best scores."""
    order = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)
    return order[:count]
