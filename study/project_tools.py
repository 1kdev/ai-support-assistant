"""Просмотр кода проекта для ассистента: экономно, по запросу, только чтение.

Модель не получает файлы целиком. Она видит краткую карту проекта (overview) и сама просит нужное строками:
  READ: имя_функции | путь | путь:от-до | путь:функция      FIND: текст или маршрут
Сервер находит функцию по индексу (ast для .py, поиск `function`/`const x =` в index.html), отдаёт только её тело
с номерами строк и общий потолок знаков. Доступ: коды проекта и rules/*.md; не отдаются .env, data/, backups/, kb/.
"""
import ast
import re
import threading

import config

BASE = config.BASE_DIR
CODE_DIRS = ("services", "support", "study", "bot", "tools", "templates", "rules")
CODE_FILES = ("app.py", "config.py", "README.md")
EXT = (".py", ".html", ".md")
DENY = re.compile(r"(^|/)(\.env|data|backups|kb|examples|scripts|__pycache__|\.git)(/|$)|token|secret|\.zip$|\.json$", re.I)
SECRET = re.compile(r"(sk-or-v1-[0-9a-fA-F]{16,}|github_pat_[A-Za-z0-9_]{20,}|\b\d{8,10}:[A-Za-z0-9_-]{30,}\b)")
MAX_RESULT = 7000          # знаков в одном ответе на READ / FIND
FILE_WHOLE = 90            # файл короче этого (в строках) отдаётся целиком

_lock = threading.Lock()
_cache = {"stamp": None, "defs": {}, "files": {}}

# Что где лежит: то, что не видно из имён файлов. Остальное (файлы и их назначение) строится само.
WHERE = """Where things live (ask via READ/FIND, do not guess line numbers):
- templates/index.html: the whole UI in one file (CSS, markup, JS). JS is split by comment banners "// ---------- … ----------" (see sections). Settings panes: openSettings, card(), fSeg/fNumber/fModel/fToggle, loadXxxPane functions. Chat: answer view, windows (win-bar), asAsk = Ассистент. api(method, url, body) calls the server.
- app.py: all Flask routes, grouped by banners "# ---------- … ----------". Chat answer: _answer_events (prompt build, model call, length fit, language). Routes: FIND "@app.post(\\"/api/...".
- support/prompt_builder.py: builds the model request for client replies (rules, knowledge base search, history, split_volatile, build_messages, _length, answer_tokens).
- services/llm_client.py: the only place that calls OpenRouter (ask, ask_stream, caching markers, retries). services/settings.py: settings that can be edited in UI (names, limits, defaults). config.py: defaults and constants.
- services/updater.py: in-app updates from GitHub / zip (inspect, apply, rollback, restart, check_remote).
- study/: Ассистент (assistant.py) and Тренировка (training.py).
- rules/*.md: texts the model follows (role, limits, chat/email rules, learned.md); kb/ (knowledge base) and data/ are private and not readable here."""


def _allowed(rel):
    rel = rel.replace("\\", "/").lstrip("./")
    if ".." in rel.split("/") or DENY.search(rel):
        return None
    if rel in CODE_FILES or (rel.split("/")[0] in CODE_DIRS and rel.endswith(EXT)):
        p = (BASE / rel)
        return p if p.is_file() else None
    return None


def _files():
    out = [p for p in CODE_FILES if (BASE / p).is_file()]
    for d in CODE_DIRS:
        base = BASE / d
        if base.is_dir():
            out += sorted(str(f.relative_to(BASE)).replace("\\", "/") for f in base.rglob("*")
                          if f.is_file() and f.suffix in EXT and "__pycache__" not in f.parts and not DENY.search(str(f.relative_to(BASE)).replace("\\", "/")))
    return out


def _read_lines(rel):
    return (BASE / rel).read_text(encoding="utf-8", errors="replace").splitlines()


def _py_defs(lines):
    try:
        tree = ast.parse("\n".join(lines))
    except SyntaxError:
        return []
    out = []

    def walk(node, prefix=""):
        for ch in ast.iter_child_nodes(node):
            if isinstance(ch, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                name = prefix + ch.name
                out.append((name, ch.lineno, getattr(ch, "end_lineno", ch.lineno)))
                if isinstance(ch, ast.ClassDef):
                    walk(ch, name + ".")
    walk(tree)
    return out


JS_DEF = re.compile(r"^(?:async\s+)?function\s+(\w+)\s*\(|^(?:const|let)\s+(\w+)\s*=\s*(?:async\s*)?(?:\(|function|\w+\s*=>)")


def _html_defs(lines):
    starts = []
    for i, line in enumerate(lines, 1):
        m = JS_DEF.match(line)
        if m:
            starts.append((m.group(1) or m.group(2), i))
    out = []
    for k, (name, a) in enumerate(starts):
        nxt = starts[k + 1][1] - 1 if k + 1 < len(starts) else len(lines)
        out.append((name, a, min(nxt, a + 220)))
    return out


def _sections(lines):
    return [(i, l.strip()) for i, l in enumerate(lines, 1) if re.match(r"^(//|#)\s*(-{5,}|={5,})", l.strip())]


def _index():
    """{имя: [(файл, от, до)]}; пересчитывается только при изменении файлов."""
    files = _files()
    stamp = tuple((f, (BASE / f).stat().st_mtime_ns) for f in files)
    with _lock:
        if _cache["stamp"] == stamp:
            return _cache
        defs, info = {}, {}
        for f in files:
            lines = _read_lines(f)
            info[f] = len(lines)
            found = _py_defs(lines) if f.endswith(".py") else _html_defs(lines) if f.endswith(".html") else []
            for name, a, b in found:
                defs.setdefault(name, []).append((f, a, b))
                if "." in name:
                    defs.setdefault(name.split(".")[-1], []).append((f, a, b))
        _cache.update(stamp=stamp, defs=defs, files=info)
        return _cache


def _first_doc(rel, lines):
    if rel.endswith(".py"):
        try:
            d = ast.get_docstring(ast.parse("\n".join(lines))) or ""
            return d.split("\n")[0][:60]
        except SyntaxError:
            return ""
    return ""


def overview():
    """Карта проекта для системного запроса: файлы с назначением и размером, разделы index.html, подсказки, где что искать."""
    idx = _index()
    rows = []
    for f, n in idx["files"].items():
        if f.endswith(".md") or n <= 2:
            continue
        rows.append(f"{f} ({n}): {_first_doc(f, _read_lines(f))}".rstrip(": "))
    sec = []
    if "templates/index.html" in idx["files"]:
        sec = [f"{i}:{t.strip('/ -=#').strip()[:45]}" for i, t in _sections(_read_lines("templates/index.html")) if t.strip("/ -=#").strip()]
    md = [f for f in idx["files"] if f.endswith(".md")]
    return ("Project files (lines): \n" + "\n".join(rows) + "\n\nindex.html sections (line:name): " + "; ".join(sec)
            + "\nRules/docs: " + ", ".join(md) + "\n\n" + WHERE)


def _clip(text):
    text = SECRET.sub("***", text)
    return text if len(text) <= MAX_RESULT else text[:MAX_RESULT] + "\n…(обрезано; запросите диапазон строк поуже)"


def _numbered(rel, a, b):
    lines = _read_lines(rel)
    a, b = max(1, a), min(len(lines), b)
    return f"== {rel}:{a}-{b} ==\n" + "\n".join(f"{i}: {lines[i - 1]}" for i in range(a, b + 1))


def _outline(rel):
    idx = _index()
    names = sorted(((a, n) for n, ds in idx["defs"].items() for f, a, b in ds if f == rel and "." not in n or (f == rel and "." in n)), key=lambda x: x[0])
    seen, out = set(), []
    for a, n in names:
        if (a, n) not in seen:
            seen.add((a, n)); out.append(f"{a}:{n}")
    sec = _sections(_read_lines(rel))
    head = f"== {rel} ({idx['files'][rel]} lines): too long to show whole. Ask READ: {rel}:FROM-TO or READ: function_name. ==\n"
    if sec:
        head += "Sections: " + "; ".join(f"{i}:{t.strip('/ -=#').strip()[:40]}" for i, t in sec if t.strip('/ -=#').strip()) + "\n"
    return head + "Definitions (line:name): " + ", ".join(out)


def read(spec):
    spec = spec.strip().strip("`'\"")
    if not spec:
        return "READ: пустой запрос."
    idx = _index()
    path, _, tail = spec.partition(":")
    rel = path.replace("\\", "/")
    if rel in idx["files"] and _allowed(rel):
        m = re.fullmatch(r"(\d+)\s*-\s*(\d+)", tail.strip()) if tail else None
        if m:
            a, b = int(m.group(1)), int(m.group(2))
            return _clip(_numbered(rel, a, min(b, a + 250)))
        if tail:                                           # путь:функция
            hits = [d for d in idx["defs"].get(tail.strip(), []) if d[0] == rel]
            if hits:
                return _clip("\n\n".join(_numbered(f, a, b) for f, a, b in hits[:2]))
            return f"В {rel} нет функции «{tail.strip()}». " + _outline(rel)
        return _clip(_numbered(rel, 1, idx["files"][rel])) if idx["files"][rel] <= FILE_WHOLE else _clip(_outline(rel))
    name = spec.split("(")[0].strip()
    hits = idx["defs"].get(name) or idx["defs"].get(name.split(".")[-1])
    if hits:
        uniq = list(dict.fromkeys(hits))
        out = _numbered(*uniq[0])
        if len(uniq) > 1:
            out += "\n(есть и другие: " + ", ".join(f"{f}:{a}" for f, a, _ in uniq[1:5]) + ")"
        return _clip(out)
    return f"«{spec}»: не найдено. Попробуйте FIND: часть имени или текст."


def find(text, limit=25):
    needle = text.strip().strip("`'\"").lower()
    if len(needle) < 2:
        return "FIND: слишком короткий запрос."
    out = []
    for f in _index()["files"]:
        for i, line in enumerate(_read_lines(f), 1):
            if needle in line.lower():
                out.append(f"{f}:{i}: {line.strip()[:130]}")
                if len(out) >= limit:
                    return _clip("\n".join(out) + f"\n…(первые {limit}; уточните запрос)")
    return _clip("\n".join(out)) if out else f"«{text}»: ничего не найдено."


COMMAND = re.compile(r"^\s*(READ|FIND)\s*:\s*(.+?)\s*$", re.I)


def parse_commands(answer):
    """Если ответ целиком состоит из строк READ:/FIND: (до трёх), возвращает их список; иначе None (это обычный ответ)."""
    lines = [l for l in answer.strip().splitlines() if l.strip()]
    cmds = [COMMAND.match(l) for l in lines]
    if not lines or len(lines) > 3 or not all(cmds):
        return None
    return [(m.group(1).upper(), m.group(2)) for m in cmds]


def run(cmds):
    return "\n\n".join(("[READ " if k == "READ" else "[FIND ") + arg + "]\n" + (read(arg) if k == "READ" else find(arg)) for k, arg in cmds)
