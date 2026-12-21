"""Shows how close in meaning a question is to the ones saved in the cache. Helps to choose
CACHE_SEMANTIC_THRESHOLD in config.py.

Run from the project folder:  python tools/check_cache.py "chart is blank"
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))   # so that config.py and the project folders are found

from support import cache
import config
from support import kb_search
from services import settings

settings.load()
question = " ".join(sys.argv[1:]).strip()
if not question:
    sys.exit('Write the question in quotes: python tools/check_cache.py "chart is blank"')
entries = cache.list_entries()
if not entries:
    sys.exit("The cache is empty.")
try:
    scores, _ = kb_search.rank(question, [e["question"] for e in entries])
except kb_search.SearchError as e:
    sys.exit(f"The search did not work: {e}")
print(f"Current threshold: {config.CACHE_SEMANTIC_THRESHOLD}. Everything above it is returned straight from the cache.\n")
for i in kb_search.top(scores, 8):
    e = entries[i]
    mark = "FROM CACHE" if scores[i] >= config.CACHE_SEMANTIC_THRESHOLD else "          "
    short = " ".join(e["question"].split())[:80]
    print(f"{scores[i]:.2f}  {mark}  [{e['group']}, {e['mode']}]  {short}")
