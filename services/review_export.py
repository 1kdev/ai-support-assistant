"""Выгрузка правил и оценок на разбор.

Собирает в один файл: правила модели (rules/*.md), оценки и замечания оператора, правки ответов, сохранённые ответы.
Личные данные клиентов (почта, телефоны, длинные номера, ключи) маскируются. Файл можно скачать или отправить
в папку review/ того же репозитория GitHub, откуда сайт получает обновления (нужен ключ с правом записи).
"""
import base64
import json
import re
import time
import urllib.error
import urllib.request

import config
from services import version

PATH = "review/export.json"
RULE_SKIP = {"role_full.md"}                       # полный текст роли в запрос не идёт и очень длинный
MAX_FEEDBACK, MAX_EDITS, MAX_ANSWERS, MAX_TEXT = 400, 300, 200, 1500


class ReviewError(Exception):
    pass


_MASKS = ((re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+"), "[email]"),
          (re.compile(r"(?:sk-or-v1-|github_pat_|ghp_)[\w-]{10,}"), "[key]"),
          (re.compile(r"\+?\d[\d\s().-]{8,}\d"), "[number]"))


def _mask(text):
    text = str(text or "")
    for rx, sub in _MASKS:
        text = rx.sub(sub, text)
    return text[:MAX_TEXT]


def _load(name):
    try:
        with open(config.BASE_DIR / "data" / name, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return None


def build():
    rules = {}
    for p in sorted((config.BASE_DIR / "rules").glob("*.md")):
        if p.name not in RULE_SKIP:
            rules[p.name] = p.read_text(encoding="utf-8")
    fb = (_load("feedback.json") or {}).get("items", [])
    fb = sorted(fb, key=lambda x: x.get("t", 0), reverse=True)[:MAX_FEEDBACK]
    feedback = [{"t": x.get("t"), "mode": x.get("mode"), "project": x.get("project"), "group": x.get("group"),
                 "score": x.get("score"), "comment": _mask(x.get("comment")), "question": _mask(x.get("question")),
                 "answer": _mask(x.get("answer")), "status": x.get("status"), "rule": _mask(x.get("rule"))} for x in fb]
    ed = (_load("edits.json") or {}).get("items", [])
    ed = [x for x in ed if x.get("changed")]
    ed = sorted(ed, key=lambda x: x.get("t", 0), reverse=True)[:MAX_EDITS]
    edits = [{"t": x.get("t"), "mode": x.get("mode"), "project": x.get("project"), "group": x.get("group"),
              "question": _mask(x.get("question")), "ai_answer": _mask(x.get("original")),
              "operator_final": _mask(x.get("final"))} for x in ed]
    ans = _load("answers.json") or []
    answers = [{"group": x.get("group"), "mode": x.get("mode"), "question": _mask(x.get("question")),
                "answer": _mask(x.get("answer"))} for x in ans[-MAX_ANSWERS:]]
    return {"made": time.strftime("%Y-%m-%d %H:%M"), "app_version": version.VERSION,
            "how_to_read": "rules: текст правил модели. feedback: оценки 1-10 и замечания оператора к ответам. "
                           "edits: что приложение написал и как оператор переписал перед отправкой. answers: сохранённые проверенные ответы. training: последняя тренировка (вопросы, ответы приложения, оценки судьи).",
            "rules": rules, "feedback": feedback, "edits": edits, "answers": answers, "training": _load("training.json")}


def dumps():
    return json.dumps(build(), ensure_ascii=False, indent=1)


def upload():
    """Кладёт файл в review/export.json репозитория обновлений. Возвращает {"path", "size", "commit"}."""
    repo = (getattr(config, "UPDATE_REPO", "") or "").strip()
    token = (getattr(config, "UPDATE_TOKEN", "") or "").strip()
    branch = (getattr(config, "UPDATE_BRANCH", "") or "main").strip()
    if not repo or not token:
        raise ReviewError("Сначала укажите репозиторий и ключ GitHub в «Настройки → Обновление».")
    data = dumps().encode("utf-8")
    url = "https://api.github.com/repos/" + repo + "/contents/" + PATH
    hdr = {"Authorization": "Bearer " + token, "Accept": "application/vnd.github+json",
           "User-Agent": "AI-Support-review", "X-GitHub-Api-Version": "2022-11-28"}

    def call(req):
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (401, 403):
                raise ReviewError("GitHub не разрешил запись (ошибка %d). Нужен ключ с правом «Contents: Read and write» на этот репозиторий." % e.code)
            raise ReviewError("GitHub ответил ошибкой %d." % e.code)
        except Exception as e:
            raise ReviewError("Нет связи с GitHub: " + str(e)[:120])

    cur = call(urllib.request.Request(url + "?ref=" + branch, headers=hdr))
    body = {"message": "Выгрузка правил и оценок " + time.strftime("%Y-%m-%d %H:%M"),
            "content": base64.b64encode(data).decode(), "branch": branch}
    if cur and cur.get("sha"):
        body["sha"] = cur["sha"]
    res = call(urllib.request.Request(url, data=json.dumps(body).encode(), method="PUT",
                                      headers={**hdr, "Content-Type": "application/json"}))
    if res is None:
        raise ReviewError("Репозиторий или ветка не найдены.")
    return {"path": PATH, "size": len(data), "commit": ((res.get("commit") or {}).get("sha") or "")[:7]}


# ---------- готовые правила из репозитория (review/proposed/) ----------
PROPOSED_DIR = "review/proposed"
ALLOWED = {"learned.md", "role.md", "limits.md", "chat.md", "email.md", "email_apps.md", "email_nestly.md"}


def _gh_get(path):
    repo = (getattr(config, "UPDATE_REPO", "") or "").strip()
    token = (getattr(config, "UPDATE_TOKEN", "") or "").strip()
    branch = (getattr(config, "UPDATE_BRANCH", "") or "main").strip()
    if not repo or not token:
        raise ReviewError("Сначала укажите репозиторий и ключ GitHub в «Настройки → Обновление».")
    req = urllib.request.Request("https://api.github.com/repos/" + repo + "/contents/" + path + "?ref=" + branch,
                                 headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github.raw+json",
                                          "User-Agent": "AI-Support-review", "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.read(2_000_000)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise ReviewError("GitHub не принял ключ или отказал (ошибка %d)." % e.code)
    except Exception as e:
        raise ReviewError("Нет связи с GitHub: " + str(e)[:120])


def apply_proposed():
    """Скачивает оптимизированные правила из review/proposed/ и заменяет ими rules/*.md.
    Старые файлы сохраняются в backups/rules-ГГГГММДД-ЧЧММСС/. Возвращает {"files": [...], "backup": "..."}."""
    listing = _gh_get(PROPOSED_DIR)
    if listing is None:
        raise ReviewError("В репозитории нет готовых правил (папка review/proposed/).")
    try:
        items = json.loads(listing)
    except Exception:
        raise ReviewError("Не удалось прочитать список файлов из GitHub.")
    names = [i["name"] for i in items if isinstance(i, dict) and i.get("name") in ALLOWED]
    if not names:
        raise ReviewError("В review/proposed/ нет подходящих файлов.")
    fresh = {}
    for n in names:
        raw = _gh_get(PROPOSED_DIR + "/" + n)
        text = (raw or b"").decode("utf-8", "replace")
        if len(text.strip()) < 20:
            raise ReviewError("Файл " + n + " пустой, замена отменена.")
        fresh[n] = text
    rules = config.BASE_DIR / "rules"
    stamp = time.strftime("%Y%m%d-%H%M%S")
    backup = config.BASE_DIR / "backups" / ("rules-" + stamp)
    backup.mkdir(parents=True, exist_ok=True)
    for n, text in fresh.items():
        cur = rules / n
        if cur.exists():
            (backup / n).write_bytes(cur.read_bytes())
        cur.write_text(text, encoding="utf-8")
    return {"files": sorted(fresh), "backup": backup.name}
