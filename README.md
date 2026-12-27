# AI Support Assistant

**by [1kdev](https://github.com/1kdev)**

**English** · [Русский](README.ru.md)

A web assistant for support operators. The operator pastes a customer's question (text or a screenshot), picks a product and a mode (chat or email), and within seconds gets a ready-to-send reply built from the company's rules and knowledge base. Replies are written by an LLM through [OpenRouter](https://openrouter.ai), so any model works: Claude, GPT, Qwen, Gemini and others.

This is my first AI side project. The repository contains **demo data only**: fictional products — the Nestly smart-home app and the Pebble Labs apps (StepUp, SleepWell, FocusFlow) — with their knowledge base, rules and templates. There are no real tickets, conversations or keys here.

The interface is available in **English and Russian**. Switch it under *Settings → Appearance → Interface language* or with the language button on the login page. The choice is stored in the `ui_lang` cookie; by default the browser language is used.

![Chat window: dialog queue on the left, a model reply grounded in the knowledge base on the right](docs/screenshots/en/chat.png)

**Contents:** [What it does](#what-it-does) · [Quick start](#quick-start) · [Setup and reference](#setup-and-reference) · [Security](#security) · [License](#author-and-license)

## What it does

### 1. Answers customers
- **Knowledge-base answers (RAG).** Only the relevant chunks of `kb/`, templates from `scripts/` and rules from `rules/` go into the model request.
- **Chat and email.** Chat replies fit the 1000-character limit; emails are built strictly from the group's template, in the customer's language.
- **Screenshots.** Paste an image with Ctrl+V and the model answers the point.
- **Operator notes.** A `//...` line after the question tells the model what to say, e.g. `//keep it short`. Frequent notes are buttons above the input.

| Operator note | Email from a template |
|---|---|
| ![Operator note and the reply built from it](docs/screenshots/en/operator-note.png) | ![Reply in Email mode](docs/screenshots/en/email.png) |

### 2. Gets better with use
- **Learning from ratings.** "Rate reply" turns an operator's remark into a rule (`rules/learned.md`) for the next replies.
- **Grounds of a reply.** Under the question the operator sees the facts the reply stands on, with quotes checked by code, the model's own conclusions and what the knowledge base lacks.
- **Knowledge gaps.** Facts the model lacked are collected in Reports: write one once and it is used in similar replies, for one product or the whole group.
- **Reply checks.** Filters remove invented links, "we'll pass it to the developers" promises and redundant greetings, and watch language and length.
- **Answer cache.** A saved good reply is returned instantly for a similar question: no model call, no cost.
- **Provider failover.** An error, a timeout or a broken answer is retried at another OpenRouter provider and the operator sees a notification. Models, prices and availability come live from OpenRouter.
- **Training.** A model writes customer-style questions, the AI answers, a judge model checks the answer against rules and knowledge base.

| Rules learned from ratings | Cache of approved replies | Training |
|---|---|---|
| ![Rules and ratings](docs/screenshots/en/settings-rules.png) | ![Reply cache](docs/screenshots/en/cache.png) | ![Training](docs/screenshots/en/training.png) |

### 3. Everything around the reply
- **Tickets.** A short problem description becomes a title and description for developers.
- **Assistant.** A general chat: analyse an error, draft a reply, discuss the project's code.
- **Usage and reports.** Token and money counter, OpenRouter balance, cost chart, report by ticket topics, model and speed settings.
- **Telegram bot and mini app** (optional).

| Ticket from raw text | Statistics and costs | Report by topics | Models and speed |
|---|---|---|---|
| ![Tickets](docs/screenshots/en/ticket.png) | ![Statistics](docs/screenshots/en/settings-stats.png) | ![Report](docs/screenshots/en/settings-report.png) | ![Models](docs/screenshots/en/settings-models.png) |

### 4. Secure and comfortable
- **Secure sign-in.** Password (Argon2id) and 2FA (TOTP), Face ID / Touch ID (passkeys), invitations, sign-in log.
- **Interface.** Light and dark themes, mobile layout, install to the home screen (PWA), dialog queue, notification center, English and Russian UI (*Settings → Appearance → Interface language*, or the globe button in the header).

| Themes | Notifications | Toasts | Mobile |
|---|---|---|---|
| ![Themes](docs/screenshots/en/settings-themes.png) | ![Notification center](docs/screenshots/en/notifications.png) | ![Toast notifications](docs/screenshots/en/toasts.png) | <img src="docs/screenshots/en/mobile.png" alt="Mobile layout" width="160"> |

*All screenshots are made on demo data in the "Dark — main" theme.*

## Quick start

Python 3.9+, Flask, OpenAI SDK (via OpenRouter), NumPy, RapidFuzz, SQLite. Plain JavaScript and CSS, no build step.

```bash
git clone https://github.com/1kdev/ai-support-assistant.git
cd ai-support-assistant
python3 -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install -r requirements.txt
cp .env.example .env               # Windows: copy .env.example .env
python app.py
```

Open http://127.0.0.1:5050 and create the administrator (see below). Then add your OpenRouter key under "Settings → Connection" or as `OPENROUTER_API_KEY` in `.env`. Get a key at https://openrouter.ai/keys.

## Setup and reference

Click a section to expand it.

<details>
<summary><b>First sign-in: administrator, password and 2FA</b> — create the administrator, recover access</summary>

There are no built-in logins or passwords: you create the administrator on the first run.

**On your own computer.** Open http://127.0.0.1:5050. If there is no administrator yet, the creation form opens right away.

1. Choose a **username**: 3–32 characters, Latin letters, digits, dot, hyphen or underscore.
2. Choose a **password**:
   - 12 to 128 characters;
   - not on the list of common and leaked passwords;
   - must not contain the username.

   A phrase of several words works well, for example `blue-kettle-flies-to-rome`.
3. Enable **two-factor authentication**: scan the QR code with any authenticator app (Google Authenticator, 1Password, the iPhone "Passwords" app, etc.) and enter the 6 digits.
4. Save the **10 backup codes**. You need them if you lose your phone, and they are not shown again.

After signing in, "Settings → Account and access" lets you:
- add Face ID / Touch ID sign-in;
- change the password;
- invite other users.

**On a server.** The browser form does not open by itself, so a random visitor cannot become the administrator. A one-time link (valid for 24 hours) is printed in the terminal on startup. You can get a new one with:

```bash
python manage.py create-admin
```

**If you forgot something:**

| Situation | Command |
|---|---|
| Forgot the password or lost the phone | `python manage.py reset USERNAME`: a link to set a new password and 2FA |
| List users | `python manage.py users` |
| End all sessions | `python manage.py logout-all` |

| Sign-in | Account and access |
|---|---|
| <img src="docs/screenshots/en/login.png" alt="Sign-in page" width="300"> | ![Account and access: Face ID, changing login and password](docs/screenshots/en/settings-account.png) |

The password encryption keys (`AUTH_PEPPER`, `AUTH_ENC_KEY`) are generated in `.env` automatically on first run. Do not change or lose them: without them existing passwords and 2FA stop working.

</details>

<details>
<summary><b>Your own projects</b> — `projects.json`, groups, knowledge base and rules</summary>

The list of products in the dropdown is defined in **`projects.json`**. Edit it by hand or in the UI: "Settings → Texts → Projects and groups". The file is validated before saving, and changes apply without a restart.

![projects.json editor in settings](docs/screenshots/en/settings-projects.png)

```json
{
  "groups": {
    "shop": { "title": "My Shop", "kb": "shop.md", "words": ["shop"] }
  },
  "projects": [
    { "name": "My Shop", "group": "shop", "platform": "", "detect": ["my\\s*shop"] }
  ],
  "platforms": {},
  "services": []
}
```

- A **group** joins projects that share a knowledge base and rules:
  - `kb/<kb>` — knowledge base;
  - `rules/email_<group>.md` — email template;
  - `rules/app_<group>.md` — app guide;
  - `scripts/<group>.csv` — ready-made replies.
- A **project** is an entry in the list. `platform` is an optional external service of the project (its support page from `platforms` is inserted into replies). `services` are names of third-party services: if a question is about another service, the cached reply is not used. `detect` is a list of words (regular expressions) by which the site hints that a question seems to be about another project.

The other texts live in folders and are also editable under "Settings → Texts":

| What | Where |
|---|---|
| Role and tone | `rules/role.md` |
| Hard limits | `rules/limits.md` |
| Chat and email rules | `rules/chat.md`, `rules/email.md` |
| Knowledge base | `kb/<file>.md`: sections `## Title`, articles `### Title` |
| Ready-made replies | `scripts/<group>.csv`, columns as in the demo files |
| Examples of good replies | `examples/` |

The knowledge-base index is rebuilt automatically when files change.

</details>

<details>
<summary><b>How it works</b> — what happens between a question and a reply</summary>

1. **Cache.** A similar saved reply is looked up first. If found, it is shown immediately and the model is not called.
2. **Preparation.** The customer's language is detected, and a helper model briefly states their goal.
3. **Search.** Knowledge-base chunks (embeddings and keywords) and matching templates are selected by the goal and the question. Learned facts and app guide sections are selected the same way, so the request does not grow with every rating; behaviour rules are always sent.
4. **Request.** The prompt parts go in this order:
   1. hard limits;
   2. role;
   3. mode rules;
   4. app guide;
   5. learned rules;
   6. knowledge base;
   7. templates;
   8. the question and the operator's note.

   The unchanging part comes first so the provider's prompt cache works.
5. **Reply.** The model streams its answer. If the sources have no answer, it returns the `NO_ANSWER` marker and the operator writes the reply themselves.
   Before the reply the model writes a hidden block: quotes from the sources, conclusions and gaps. The code cuts it out, checks the quotes and shows the result to the operator only (`GROUNDS` in `config.py`).
6. **Checks.** Links, numbers, button names and menu paths in the draft are compared with the sources by code. The model rereads the draft only if something is missing there, there is an operator note, or the customer reports losses or complains. Filters then clean the reply and shorten it to the chat limit when needed.

</details>

<details>
<summary><b>Project structure</b></summary>

```
app.py                 Flask app and API
config.py              default settings (model, limits, port)
projects.json          projects and groups
manage.py              administrator commands
auth/                  sign-in: passwords, 2FA, passkeys, sessions
services/              LLM client, models, usage, updates, backups, i18n
support/               core: prompt building, knowledge-base search, checks, cache, ratings
study/                 "Assistant" and "Training"
bot/                   Telegram bot
templates/, static/    interface
kb/, rules/, scripts/, examples/   texts (demo)
data/                  created on start: cache, history, settings (not in git)
```

</details>

<details>
<summary><b>Localisation</b> — adding a language</summary>

English strings are the source of truth in the code and double as dictionary keys. Russian translations are plain dictionaries:

- front end: `static/common/i18n.js` (`t("English text")`) and `static/common/i18n/ru.*.js`;
- back end: `services/i18n.py` (`tr("English text")`) and `services/lang/ru_*.py`;
- the Telegram bot replies in the language set by `BOT_LANG` (`en` or `ru`) in `.env`.

To add a language, add a code to `SUPPORTED` in both `i18n.js` and `services/i18n.py` and provide the dictionaries.

</details>

<details>
<summary><b>Deploying to a server</b> — reverse proxy, systemd</summary>

By default the app listens only on `127.0.0.1:5050`. On a server, put a reverse proxy with HTTPS (Caddy or nginx) in front of it and set in `.env`:

```
AUTH_PUBLIC_URL=https://your-domain.example
AUTH_BEHIND_PROXY=1
```

It is convenient to run it as a systemd service under a dedicated user. All environment variables are described in `.env.example`.

</details>


## Security

- The `.env` file and the `data/` folder are kept out of git (see `.gitignore`).
- Passwords are stored as Argon2id hashes with a pepper; 2FA secrets are encrypted with AES-GCM.
- Everything accumulated during work (conversations, ratings, cache) lives in `data/`. Do not publish that folder.

## Author and license

Author: **1kdev** — https://github.com/1kdev

License: MIT with mandatory attribution, see [LICENSE](LICENSE) and [NOTICE](NOTICE). The code may be freely used and modified, but any copy's interface must keep the visible **by 1kdev** signature linking to https://github.com/1kdev.

The site checks the signature itself (`services/attribution.py` on the server and `authorOk()` in `static/app/app.js`). If the signature is removed, changed or hidden, the site stops and shows a "Site stopped" page. Removing the signature or these checks violates the license.
