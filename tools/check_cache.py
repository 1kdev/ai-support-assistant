"""Показывает, насколько вопрос близок по смыслу к сохранённым в кэше. Помогает подобрать
CACHE_SEMANTIC_THRESHOLD в config.py.

Запуск из папки проекта:  python tools/check_cache.py "chart is blank"
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # чтобы находились config.py и папки проекта

from support import cache
import config
from support import kb_search
from services import settings

settings.load()
question = " ".join(sys.argv[1:]).strip()
if not question:
    sys.exit('Напишите вопрос в кавычках: python tools/check_cache.py "chart is blank"')
entries = cache.list_entries()
if not entries:
    sys.exit("Кэш пуст.")
try:
    scores, _ = kb_search.rank(question, [e["question"] for e in entries])
except kb_search.SearchError as e:
    sys.exit(f"Поиск не сработал: {e}")
print(f"Порог сейчас: {config.CACHE_SEMANTIC_THRESHOLD}. Всё, что выше, отдаётся прямо из кэша.\n")
for i in kb_search.top(scores, 8):
    e = entries[i]
    mark = "ИЗ КЭША" if scores[i] >= config.CACHE_SEMANTIC_THRESHOLD else "       "
    short = " ".join(e["question"].split())[:80]
    print(f"{scores[i]:.2f}  {mark}  [{e['group']}, {e['mode']}]  {short}")
