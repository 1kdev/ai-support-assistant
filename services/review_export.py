"""Export of rules and ratings for review.

Collects into one file: the model rules (rules/*.md), operator ratings and remarks, answer edits, saved answers.
Customer personal data (email, phones, long numbers, keys) is masked. The file can be downloaded or sent
to the review/ folder of the same GitHub repository the site gets updates from (a key with write access is needed).
"""
import base64
import json
import re
import time
import urllib.error
import urllib.request

import config
from services.i18n import tr
from services import version

PATH = "review/export.json"
RULE_SKIP = {"role_full.md"}                       # the full role text is not sent in the request and is very long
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
            "how_to_read": "rules: the model rule texts. feedback: 1-10 ratings and operator remarks on answers. "
                           "edits: what the app wrote and how the operator rewrote it before sending. answers: saved verified answers. training: the latest training run (questions, app answers, judge ratings).",
            "rules": rules, "feedback": feedback, "edits": edits, "answers": answers, "training": _load("training.json")}


def dumps():
    return json.dumps(build(), ensure_ascii=False, indent=1)


def upload():
    """Puts the file into review/export.json of the updates repository. Returns {"path", "size", "commit"}."""
    repo = (getattr(config, "UPDATE_REPO", "") or "").strip()
    token = (getattr(config, "UPDATE_TOKEN", "") or "").strip()
    branch = (getattr(config, "UPDATE_BRANCH", "") or "main").strip()
    if not repo or not token:
        raise ReviewError(tr("First set the repository and GitHub key in Settings -> Update."))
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
                raise ReviewError(tr("GitHub refused to write (error {code}). A key with the \"Contents: Read and write\" permission on this repository is needed.", code=e.code))
            raise ReviewError(tr("GitHub returned error {code}.", code=e.code))
        except Exception as e:
            raise ReviewError(tr("Cannot reach GitHub: {err}", err=str(e)[:120]))

    cur = call(urllib.request.Request(url + "?ref=" + branch, headers=hdr))
    body = {"message": "Export of rules and ratings " + time.strftime("%Y-%m-%d %H:%M"),
            "content": base64.b64encode(data).decode(), "branch": branch}
    if cur and cur.get("sha"):
        body["sha"] = cur["sha"]
    res = call(urllib.request.Request(url, data=json.dumps(body).encode(), method="PUT",
                                      headers={**hdr, "Content-Type": "application/json"}))
    if res is None:
        raise ReviewError(tr("Repository or branch not found."))
    return {"path": PATH, "size": len(data), "commit": ((res.get("commit") or {}).get("sha") or "")[:7]}


# ---------- ready rules from the repository (review/proposed/) ----------
PROPOSED_DIR = "review/proposed"
ALLOWED = {"learned.md", "role.md", "limits.md", "chat.md", "email.md", "email_apps.md", "email_nestly.md"}


def _gh_get(path):
    repo = (getattr(config, "UPDATE_REPO", "") or "").strip()
    token = (getattr(config, "UPDATE_TOKEN", "") or "").strip()
    branch = (getattr(config, "UPDATE_BRANCH", "") or "main").strip()
    if not repo or not token:
        raise ReviewError(tr("First set the repository and GitHub key in Settings -> Update."))
    req = urllib.request.Request("https://api.github.com/repos/" + repo + "/contents/" + path + "?ref=" + branch,
                                 headers={"Authorization": "Bearer " + token, "Accept": "application/vnd.github.raw+json",
                                          "User-Agent": "AI-Support-review", "X-GitHub-Api-Version": "2022-11-28"})
    try:
        with urllib.request.urlopen(req, timeout=40) as r:
            return r.read(2_000_000)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise ReviewError(tr("GitHub did not accept the key or refused (error {code}).", code=e.code))
    except Exception as e:
        raise ReviewError(tr("Cannot reach GitHub: {err}", err=str(e)[:120]))


def apply_proposed():
    """Downloads the optimised rules from review/proposed/ and replaces rules/*.md with them.
    Old files are saved to backups/rules-YYYYMMDD-HHMMSS/. Returns {"files": [...], "backup": "..."}."""
    listing = _gh_get(PROPOSED_DIR)
    if listing is None:
        raise ReviewError(tr("The repository has no ready rules (review/proposed/ folder)."))
    try:
        items = json.loads(listing)
    except Exception:
        raise ReviewError(tr("Could not read the file list from GitHub."))
    names = [i["name"] for i in items if isinstance(i, dict) and i.get("name") in ALLOWED]
    if not names:
        raise ReviewError(tr("There are no suitable files in review/proposed/."))
    fresh = {}
    for n in names:
        raw = _gh_get(PROPOSED_DIR + "/" + n)
        text = (raw or b"").decode("utf-8", "replace")
        if len(text.strip()) < 20:
            raise ReviewError(tr("File {name} is empty, replacement cancelled.", name=n))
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
