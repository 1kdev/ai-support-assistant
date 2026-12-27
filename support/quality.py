"""Quality checks: regression (a set of questions with expected facts) and reconciliation of the knowledge base and saved answers with FACT rules.

Regression: each case goes through the normal answer path (without the cache, without writing to the history and without learning from notes),
then the main judge model compares the answer with the expectations: "must be" and "must not be". Result: X of Y passed.
Reconciliation: FACT rules are considered true. The model looks for saved answers and knowledge-base fragments that contradict them
and proposes an exact replacement of the fragment. It changes nothing itself: the fix is applied by your button, with a copy of the file.
"""
import base64
import json
import re
import shutil
import threading
import time
import uuid

import config
from services import events, llm_client, usage
from services.i18n import current_lang, tr
from support import cache, feedback, kb_search, projects, prompt_builder
from support.langutil import language_name, tr_in

CASES_FILE = config.DATA_DIR / "regression.json"
RUNS_FILE = config.DATA_DIR / "quality_runs.json"
REC_FILE = config.DATA_DIR / "reconcile.json"
IMG_DIR = config.DATA_DIR / "quality"
_lock = threading.RLock()
_state = {"run": False, "rec": False, "progress": ""}

SEED = [   # demo cases: (project, question, image from data/quality, what must be present, what must not be)
    ("StepUp", "is the app free?", "",
     ["StepUp is free", "Premium is optional"], ["says it has no information"]),
    ("Nestly", "my thermostat won't connect to wifi", "",
     ["empathy for the problem", "only 2.4 GHz Wi-Fi is supported"], ["says the request was forwarded to developers"]),
    ("Nestly", "can I share the home with my wife on the free plan?", "",
     ["sharing is available on Plus only"], ["says it works on Starter"]),
    ("SleepWell", "my sleep was not recorded last night", "",
     ["empathy for the problem", "allow the microphone permission", "do not close the app at night"],
     ["promises to fix it"]),
    ("FocusFlow", "Je veux annuler mon abonnement Premium", "",
     ["the reply is in French", "cancel in the store where it was bought"], ["promises a refund"]),
]


# ---------------- storage ----------------
def _read(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def _write(path, data):
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1)
    tmp.replace(path)


def cases():
    with _lock:
        data = _read(CASES_FILE, None)
        if not isinstance(data, list):
            data = [{"id": "c" + uuid.uuid4().hex[:8], "project": p, "question": q, "image": img, "expect": e, "forbid": f}
                    for p, q, img, e, f in SEED]
            _write(CASES_FILE, data)
        return data


def add_case(project, question, expect, forbid):
    if project not in projects.PROJECTS:
        raise ValueError(tr("Unknown project."))
    question = (question or "").strip()[:3000]
    expect = [x.strip()[:300] for x in expect if x.strip()][:10]
    forbid = [x.strip()[:300] for x in forbid if x.strip()][:10]
    if not question or not (expect or forbid):
        raise ValueError(tr("A question and at least one expectation are required."))
    with _lock:
        data = cases()
        item = {"id": "c" + uuid.uuid4().hex[:8], "project": project, "question": question, "image": "", "expect": expect, "forbid": forbid}
        data.append(item)
        _write(CASES_FILE, data)
    return item


def delete_case(case_id):
    with _lock:
        data = cases()
        left = [c for c in data if c["id"] != case_id]
        _write(CASES_FILE, left)
        return len(left) != len(data)


def image_url(name):
    p = IMG_DIR / name
    if not name or "/" in name or not p.is_file():
        return None
    return "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode()


def _progress_text():
    """Progress line for the UI, rendered at request time in the UI language (the state holds a tuple, not text)."""
    p = _state["progress"]
    if not p:
        return ""
    kind, *a = p
    if kind == "case":
        return tr("Case {n} of {total}", n=a[0], total=a[1])
    if kind == "answers":
        return tr("Reconciling answers: {group} {first}-{last} of {total}", group=a[0], first=a[1], last=a[2], total=a[3])
    return tr("Reconciling knowledge base: {group} {first}-{last} of {total}", group=a[0], first=a[1], last=a[2], total=a[3])


def status():
    return {"cases": cases(), "run": _read(RUNS_FILE, {}) if isinstance(_read(RUNS_FILE, {}), dict) else {},
            "reconcile": _read(REC_FILE, {}), "running": _state["run"], "reconciling": _state["rec"], "progress": _progress_text()}


def _spend(tokens):
    if tokens:
        usage.add(**tokens)


def _json(text):
    """The first JSON object or array in the model reply (extra text may follow it)."""
    text = text or ""
    for i, ch in enumerate(text):
        if ch in "[{":
            try:
                return json.JSONDecoder().raw_decode(text[i:])[0]
            except ValueError:
                continue
    return None


# Phrases by which the model says "this is not a real violation" in its 'problem' text; such items are dropped.
# Russian phrases stay because the model may write the problem in Russian (Russian UI).
_NOT_REAL = re.compile(r"no violation|no contradiction|not a contradiction|does not contradict|doesn't contradict|not contradict|no direct contradiction|incomplete|merely less detailed|consistent with|compatible with|minor|empty list|generally correct|acceptable|не наруша|нарушени[яй] нет|не противореч|спорно|неполнот|прямого противоречия|не является противореч|соответствует|сомнител|незначительн|не является явн|явного нарушения нет|пустой список|в целом корректн|допустим", re.I)


def _ask_json(prompt, max_tokens, lang=None):
    try:
        text, tokens = llm_client.ask([{"role": "user", "content": prompt.replace("{language}", language_name(lang))}], max_tokens=max_tokens, temperature=0)
    except llm_client.LLMError:
        return []
    _spend(tokens)
    data = _json(text)
    return data if isinstance(data, list) else []


# ---------------- regression ----------------
JUDGE = ("You grade a support chatbot reply against the operator's expectations. "
         "MUST items: each must be clearly present in the reply (same meaning, any language or wording). "
         "MUST NOT items: none may be present. Judge the meaning, be fair and literal, do not invent requirements. "
         "Decide first, then list: write the note, and put an item into a list only if the note says it is really missing or present. "
         "Return ONLY JSON with the keys in this order: {\"note\": \"one short sentence in {language}\", \"missing\": [MUST items not present], \"violated\": [MUST NOT items present]}.")


def _judge(case, answer, lang=None):
    user = ("MUST:\n" + "\n".join("- " + x for x in case["expect"]) + "\n\nMUST NOT:\n" + "\n".join("- " + x for x in case["forbid"])
            + "\n\nCLIENT MESSAGE:\n" + case["question"][:1500] + "\n\nREPLY:\n" + (answer or ""))
    text, tokens = llm_client.ask([{"role": "system", "content": JUDGE.replace("{language}", language_name(lang))}, {"role": "user", "content": user}], max_tokens=400, temperature=0)
    _spend(tokens)
    data = _json(text) or {}
    return [str(x) for x in data.get("missing", [])], [str(x) for x in data.get("violated", [])], str(data.get("note", ""))[:300]


def start_run(answer_fn):
    """answer_fn(case) -> (answer, info): the normal answer path from app.py. Runs in the background."""
    lang = current_lang()          # captured here: the worker thread has no request
    with _lock:
        if _state["run"]:
            return False
        _state["run"] = True

    def go():
        results, t0 = [], time.time()
        cost0 = usage.summary()["cost_usd"]
        try:
            items = cases()
            for n, c in enumerate(items, 1):
                _state["progress"] = ("case", n, len(items))
                try:
                    answer, info = answer_fn(c)
                    missing, violated, note = _judge(c, answer, lang)
                    results.append({"id": c["id"], "project": c["project"], "question": c["question"][:300], "answer": answer,
                                    "ok": not missing and not violated, "missing": missing, "violated": violated, "note": note,
                                    "verify": info.get("verify"), "seconds": info.get("seconds")})
                except Exception as e:
                    results.append({"id": c["id"], "project": c["project"], "question": c["question"][:300], "answer": "",
                                    "ok": False, "missing": [], "violated": [], "note": tr_in(lang, "Error: ") + str(e)[:200]})
            passed = sum(1 for r in results if r["ok"])
            run = {"t": int(time.time()), "seconds": round(time.time() - t0), "total": len(results), "passed": passed,
                   "cost": round(usage.summary()["cost_usd"] - cost0, 4), "results": results}
            _write(RUNS_FILE, run)
            events.push(tr_in(lang, "Quality check: {passed} of {total} passed", passed=passed, total=len(results)), {"settings": "quality"}, "ok" if passed == len(results) else "warn")
        finally:
            _state["run"] = False
            _state["progress"] = ""
    threading.Thread(target=go, daemon=True).start()
    return True


# ---------------- reconciliation with FACT rules ----------------
REC_ANSWERS = ("FACT rules below are verified true. Find saved support answers that CONTRADICT a FACT (state something the FACT says is false, "
               "or promise something the FACT forbids). Include ONLY clear, certain contradictions. Do NOT include answers that are merely incomplete, "
               "about other topics, or that you think are fine: never output an item that says there is no violation. "
               "Return ONLY a JSON array: [{\"id\": \"<answer id>\", \"fact\": \"<fact id>\", \"problem\": \"one sentence in {language}\"}], or [].\n\n"
               "FACT RULES:\n{facts}\n\nSAVED ANSWERS:\n{answers}")
REC_KB = ("FACT rules below are verified true. Below each FACT are knowledge-base passages. Find passages with a sentence that CONTRADICTS the FACT. "
          "Include ONLY clear, certain contradictions; ignore passages that are only less detailed or about other things, and never output an item that says there is no contradiction. For each contradiction quote the exact sentence from the passage "
          "(copy it character for character) and write a corrected sentence that agrees with the FACT, in the passage's language and style. "
          "Return ONLY a JSON array: [{\"fact\": \"<fact id>\", \"quote\": \"<exact sentence>\", \"fix\": \"<corrected sentence>\", \"problem\": \"one sentence in {language}\"}], or [].\n\n{items}")


def _facts(group):
    return [r for r in feedback.rules() if r["group"] in (group, "all") and r["text"].upper().startswith("FACT")]


def start_reconcile():
    lang = current_lang()          # captured here: the worker thread has no request
    with _lock:
        if _state["rec"]:
            return False
        _state["rec"] = True

    def go():
        cost0 = usage.summary()["cost_usd"]
        out = {"t": int(time.time()), "answers": [], "kb": []}
        try:
            entries = cache.list_entries()
            by_id = {e["id"]: e for e in entries}
            for group, kb_name in projects.GROUPS.items():
                facts = _facts(group)
                if not facts:
                    continue
                fact_text = "\n".join(f"{r['id']}: {r['text']}" for r in facts)
                fact_ids = {r["id"] for r in facts}
                # saved answers in batches
                ents = [e for e in entries if e["group"] == group]
                for i in range(0, len(ents), 12):
                    _state["progress"] = ("answers", group, i + 1, min(i + 12, len(ents)), len(ents))
                    batch = "\n\n".join(f"[{e['id']}] Q: {e['question'][:300]}\nA: {e['answer'][:900]}" for e in ents[i:i + 12])
                    for x in _ask_json(REC_ANSWERS.replace("{facts}", fact_text[:14000]).replace("{answers}", batch), 900, lang):
                        if not isinstance(x, dict) or _NOT_REAL.search(str(x.get("problem", ""))):
                            continue
                        e = by_id.get(str(x.get("id")))
                        if e and str(x.get("fact")) in fact_ids:
                            out["answers"].append({"entry_id": e["id"], "question": e["question"][:300], "answer": e["answer"][:1200],
                                                   "fact": str(x.get("fact")), "fact_text": next(r["text"] for r in facts if r["id"] == str(x.get("fact")))[:300],
                                                   "problem": str(x.get("problem", ""))[:300], "group": group})
                # knowledge base: the closest articles for each FACT
                texts = [c["text"] for c in kb_search.split_kb(prompt_builder.read_text(prompt_builder.KB_DIR / kb_name))]
                items = []
                try:
                    matrix, _ = kb_search.cross_scores([r["text"] for r in facts], texts)
                except Exception:
                    matrix = None
                for n, r in enumerate(facts):
                    if matrix is None:
                        break
                    top = sorted(range(len(texts)), key=lambda j: -matrix[n][j])[:3]
                    psg = "\n---\n".join(texts[j][:1800] for j in top)
                    items.append(f"FACT {r['id']}: {r['text']}\nPASSAGES:\n{psg}")
                for i in range(0, len(items), 6):
                    _state["progress"] = ("kb", group, i + 1, min(i + 6, len(items)), len(items))
                    found = _ask_json(REC_KB.replace("{items}", "\n\n=====\n".join(items[i:i + 6])), 1400, lang)
                    kb_text = prompt_builder.read_text(prompt_builder.KB_DIR / kb_name)
                    for x in found:
                        if not isinstance(x, dict) or _NOT_REAL.search(str(x.get("problem", ""))):
                            continue
                        quote, fix = str(x.get("quote", "")).strip(), str(x.get("fix", "")).strip()
                        if quote and fix and quote in kb_text and str(x.get("fact")) in fact_ids \
                                and not any(k["quote"] == quote for k in out["kb"]):
                            out["kb"].append({"id": "k" + uuid.uuid4().hex[:8], "file": f"kb/{kb_name}", "quote": quote[:1500], "fix": fix[:1500],
                                              "fact": str(x.get("fact")), "problem": str(x.get("problem", ""))[:300], "group": group})
            out["cost"] = round(usage.summary()["cost_usd"] - cost0, 4)
            _write(REC_FILE, out)
            n = len(out["answers"]) + len(out["kb"])
            events.push(tr_in(lang, "Reconciliation with FACT rules: discrepancies found: {n}", n=n), {"settings": "quality"}, "warn" if n else "ok")
        except Exception as e:
            out["error"] = str(e)[:300]
            _write(REC_FILE, out)
        finally:
            _state["rec"] = False
            _state["progress"] = ""
    threading.Thread(target=go, daemon=True).start()
    return True


def apply_kb_fix(item_id):
    """Replaces the found phrase in the knowledge base with the corrected one. A copy of the file is made first in backups/file-edits/."""
    with _lock:
        rec = _read(REC_FILE, {})
        item = next((k for k in rec.get("kb", []) if k["id"] == item_id), None)
        if not item:
            raise ValueError(tr("There is no such discrepancy. Run the reconciliation again."))
        path = config.BASE_DIR / item["file"]
        text = path.read_text(encoding="utf-8")
        if item["quote"] not in text:
            raise ValueError(tr("This phrase is no longer in the base: it was changed. Run the reconciliation again."))
        bdir = config.BASE_DIR / "backups" / "file-edits"
        bdir.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, bdir / (time.strftime("%Y%m%d-%H%M%S-") + item["file"].replace("/", "__")))
        path.write_text(text.replace(item["quote"], item["fix"], 1), encoding="utf-8")
        rec["kb"] = [k for k in rec["kb"] if k["id"] != item_id]
        _write(REC_FILE, rec)
    return item


def dismiss(kind, item_id):
    with _lock:
        rec = _read(REC_FILE, {})
        if kind == "kb":
            rec["kb"] = [k for k in rec.get("kb", []) if k["id"] != item_id]
        else:
            rec["answers"] = [a for a in rec.get("answers", []) if a["entry_id"] != item_id]
        _write(REC_FILE, rec)
