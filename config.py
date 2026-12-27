"""All project settings in one place."""
import os
from pathlib import Path

from dotenv import load_dotenv

BASE_DIR = Path(__file__).parent
load_dotenv(BASE_DIR / ".env")

# Every file the program writes itself (answer cache, window history, token counter, search index,
# settings saved from the UI) lives in the data/ folder. The texts you edit by hand stay
# in rules/, kb/, examples/, scripts/.
DATA_DIR = BASE_DIR / "data"
DATA_FILES = ("answers.json", "chat_log.json", "chat_meta.json", "kb_index.json", "settings.json", "models_cache.json",
              "telegram_bot.json", "usage.json", "usage_history.jsonl",
              "feedback.json", "questions_log.json", "quality_runs.json", "gaps.json", "edits.json", "stale.json")
DATA_DIR.mkdir(exist_ok=True)
# Migration from the old layout: a data file left in the project root is moved into data/ once.
# If data/ already has such a file, the root one is left alone.
for _name in DATA_FILES:
    _old = BASE_DIR / _name
    if _old.is_file() and not (DATA_DIR / _name).exists():
        _old.replace(DATA_DIR / _name)

# --- Model (via OpenRouter, openrouter.ai) ---
# The model name and API address are changed here, on one line.
# The model can also be changed in the UI, under "Settings".
MODEL = "qwen/qwen3.8-flash"
VISION_MODEL = "qwen/qwen3.7-flash"
BASE_URL = "https://openrouter.ai/api/v1"
# The key is read from the .env file (see .env.example) or entered under "Settings".
API_KEY = os.getenv("OPENROUTER_API_KEY", "")
# Optional OpenRouter management key (openrouter.ai/settings/management-keys).
# Only needed for the per-day spending chart straight from OpenRouter ("Statistics" section).
MANAGEMENT_KEY = os.getenv("OPENROUTER_MANAGEMENT_KEY", "")
UPDATE_TOKEN = os.getenv("UPDATE_GITHUB_TOKEN", "")      # GitHub token for updates from a private repository (stored in .env, never committed)
UPDATE_REPO = ""                                          # repository with updates, e.g. "NAME/REPO" (set under "Settings -> Update")
UPDATE_BRANCH = "main"
UPDATE_AUTO = False                                       # True: new versions from the repository are installed automatically (restart takes 2-3 seconds)

TEMPERATURE = 0.3
ENABLE_THINKING = False      # thinking mode is off
MAX_ANSWER_TOKENS = 940     # maximum model answer length
# Answer length, separately for chat and for emails (changed under "Settings -> Answers"):
# "rules" = as written in rules/chat.md or rules/email.md, "short", "medium", "long", "full".
CHAT_LENGTH = "rules"
EMAIL_LENGTH = "long"
# Custom range (the "custom" option above): chat in characters with spaces, email in sentences of the main body.
CHAT_LENGTH_MIN = 300
CHAT_LENGTH_MAX = 800
EMAIL_SENTENCES_MIN = 5
EMAIL_SENTENCES_MAX = 8
REQUEST_TIMEOUT = 60         # seconds

# --- Speed and cost (changed under "Settings -> Models") ---
# Cheap fast model for service tasks: detecting the customer's language, translating the answer. Empty = main model.
FAST_MODEL = "qwen/qwen3.7-flash"
# Fallback model: if the main one fails (timeout, 429, 5xx, no provider), the same request goes to it.
# Empty = no fallback. Key and balance errors are not retried on the fallback.
FALLBACK_MODEL = "anthropic/claude-haiku-5.5"
# Main model provider: "" (automatic), "sort:throughput" (fastest), "sort:latency" (quickest response),
# "sort:price" (cheapest) or a provider name, e.g. "anthropic", "alibaba".
PROVIDER = ""
# The answer is shown as it is written (first words after a second) instead of all at once at the end.
STREAM = True
# Request cache: the constant part (rules, role) is billed at up to a 90% discount and processed faster.
# TTL: how many minutes the cache lives without hits: "5m" (cheaper write) or "1h" (if requests come less often than every 5 minutes).
PROMPT_CACHE = True
PROMPT_CACHE_TTL = "5m"

# Token limit for all time (input + output). 0 = no limit.
# When the limit is reached, model requests are blocked (the cache keeps working).
TOKEN_LIMIT = 0

# --- Operator helpers ---
# Ticket topic: the service model briefly writes what the customer's question is about ("device won't connect"). Shown above the answer,
# used in the tab title and in the report.
TOPIC_ENABLED = True
# Backups: once a day the data/ folder and your texts (rules, kb, examples, scripts) are saved to backups/.
BACKUP_DIR = BASE_DIR / "backups"
BACKUP_AUTO = True
BACKUP_KEEP = 14            # how many latest backups to keep
# Warning when the OpenRouter balance (or key limit) drops below this amount, $. 0 = no warning.
BALANCE_WARN_USD = 1.0
# "Rate answer": from the operator's remark the model builds a general rule and adds it to rules/learned.md if it is not there yet.
# False: the rule is only suggested, you add it yourself under "Settings -> Rules and ratings".
FEEDBACK_AUTO_RULES = True

# Outdated answers: after a knowledge base edit, saved answers close to the changed articles (0..1) are flagged.
# Higher = more careful (fewer flags). The language model is not called for this.
STALE_THRESHOLD = 0.60

# --- Cache of approved answers ---
CACHE_THRESHOLD = 85         # 0-100, how similar questions must be
# Semantic cache search (embeddings): kicks in when there is no match by letters.
# "chart is blank" will find a saved "my chart is not loading".
CACHE_SEMANTIC = True
# Semantic similarity from 0 to 1 from which an answer is served straight from the cache.
# Higher = more careful (finds less often). Lower = bolder (may return the answer to a neighbouring question,
# e.g. "how to withdraw" instead of "how to top up"). tools/check_cache.py helps to tune it.
CACHE_SEMANTIC_THRESHOLD = 0.80
ANSWERS_FILE = DATA_DIR / "answers.json"
USAGE_FILE = DATA_DIR / "usage.json"
HISTORY_FILE = DATA_DIR / "usage_history.jsonl"   # request history for the cost chart

# --- Examples in the prompt ---
EXAMPLES_COUNT = 3           # how many of the most similar examples to include

# How many latest window answers the model sees if "dialogue context" is on for the window.
CONTEXT_ANSWERS = 3

# Cumulative summary of the "Reply" branch: each entry stores a compressed retelling of the whole chain before it.
# How many days a summary lives. Older ones are deleted from history and the branch is rebuilt the old way.
BRANCH_SUMMARY_DAYS = 7

TICKET_EXAMPLES = 3     # how many of the most similar ticket examples to send to the model

# --- Knowledge base search (embeddings) ---
# Instead of the whole knowledge base the model gets only the articles and templates that fit the question.
# This cuts token usage several times over. False = send everything, as before.
KB_SEARCH = True
KB_BUDGET = 10000            # how many characters of knowledge base articles to put in the request
KB_MIN_CHUNKS = 3            # but at least this many articles
SCRIPTS_TOP = 4             # how many of the best matching ready templates to put in the request
# Closeness cut-off: only what is not much weaker than the best match goes into the request.
# 0.8 = "no worse than 80% of the best". Fewer tokens and fewer irrelevant articles. 0 = cut-off off (as before).
KB_RELATIVE = 0.8            # knowledge base articles (at least KB_MIN_CHUNKS articles are sent anyway)
SCRIPTS_RELATIVE = 0.9      # ready templates
SCRIPTS_MIN = 2              # but at least this many templates
SAVED_RELATIVE = 0.8         # similar answers from the cache
# If the model with the trimmed knowledge base answered UNKNOWN_MARK, the request is repeated with the whole base.
KB_FULL_RETRY = True
# How many similar cached answers to show the model (except an exact cache hit).
# This way the model answers from a saved answer even if the question is worded differently.
SAVED_TOP = 2
SAVED_MIN_SCORE = 0.35       # below this closeness (0-1) a saved question is considered unrelated
EMBED_MODEL = "qwen/qwen3-embedding-8b"   # embeddings model on OpenRouter
EMBED_DIMS = 1024            # how many numbers to shorten the vector to
EMBED_TEXT_MAX = 8000        # how many characters of an article go into the vector calculation
# Draft check by the model (when it is on in the settings). False: links, numbers, names and menu paths are compared with the sources by code,
# and the model is called only if something is missing there, there is an operator note, or the client reports losses or complains.
# True: every reply (one more small request).
VERIFY_ALWAYS = False
# Rules from ratings and the app guide: behaviour rules always go into the request, while facts, special cases and guide sections
# are selected by the topic of the question. Without a limit the request grows with every rating.
RULES_BUDGET = 4000          # characters of facts and special cases (behaviour rules come on top)
RULES_LINKED_BUDGET = 1500   # plus: characters of rules close to the selected articles, because they correct those articles
GUIDE_BUDGET = 2500          # characters of guide sections (but at least two sections); a shorter guide is sent whole
EMBED_WAIT = 4.0             # how many seconds to wait for the question vector before falling back to word matching
KB_CHUNK_MAX = 5000          # longer articles are split into parts
TICKET_TEMPERATURE = 0.4
EMBED_QUERY_PREFIX = ("Instruct: Given a customer support question, retrieve help articles "
                      "and reply templates that answer it\nQuery: ")

# --- Ready answer templates (scripts/ folder, CSV exports from Notion) ---
# For Nestly only templates with these statuses are used (draft "Ideas" are skipped).
SCRIPT_STATUSES = ("Accepted", "In progress")


# --- Telegram bot ---
# The bot token is entered under "Settings" on the site (or as a TELEGRAM_BOT_TOKEN line in .env).
# The bot answers only these Telegram IDs and completely ignores everyone else.
# To add a person: append their ID separated by a comma, e.g. (8645725153, 123456789).
TELEGRAM_ALLOWED_IDS = (8645725153,)

# --- Server ---
HOST = "127.0.0.1"           # localhost only
PORT = 5050

# Grounds of an answer: before the reply the model privately names the facts with quotes, its conclusions and what the knowledge base
# does not contain; the code checks the quotes. The client never sees this block. False: replies go without it.
GROUNDS = True

# What the model must answer when the knowledge base has no answer.
# Marker string kept in Russian on purpose: existing rules, saved data and detection rely on it.
UNKNOWN_MARK = "NO_ANSWER"


# --- added by the 2026-11-18 update ---
ASSISTANT_MODEL = ""          # empty = main model
ASSISTANT_MAX_TOKENS = 1500   # maximum answer length
ASSISTANT_TEMPERATURE = 0.5
ASSISTANT_CONTEXT_MESSAGES = 10   # how many latest messages the model sees
ASSISTANT_SUMMARY_EVERY = 8
ASSISTANT_MESSAGE_MAX = 8000      # longer messages are truncated before sending (characters)
ASSISTANT_MAX_CHATS = 30
ASSISTANT_CODE_LOOKUP = True   # the assistant may browse the project code (read-only, on request)
ASSISTANT_LOOKUPS = 3          # how many code browsing rounds per question
ASSISTANT_LOOKUP_CHARS = 16000 # how many characters of code in total are provided per question