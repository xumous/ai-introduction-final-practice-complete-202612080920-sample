# Mind Companion — AI Introduction Final Practice (Project 08)

An offline, bilingual mental-health *companion* that listens in a structured way: it reflects, names the
emotion, explores, and only then suggests a small step. It is **not** a therapist and never pretends to
diagnose. Crisis language immediately switches the conversation to a safety protocol with hotlines.

- **Backend**: Python 3.11+ / Flask, SQLite, pure-Python algorithms (no scikit-learn, no LLM API).
- **Frontend**: Vue 3 (local `vue.global.prod.js`), hand-written SVG charts, EN/ZH switch.
- **Desktop + web in one binary**: the EXE serves `0.0.0.0:17838` and opens a chromeless Edge window.

## 1. Demo accounts

| Role   | Username  | Password       |
|--------|-----------|----------------|
| Admin  | `admin`   | `Admin@2026`   |
| Member | `student` | `Student@2026` |

Registration is open on the sign-in screen. Administrators can create, disable, reset and delete accounts
(the last active administrator is protected by the shared `core/server.py`).

## 2. Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only
```

Open <http://127.0.0.1:17838/>.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\MindCompanion.exe` (~12–18 MB, icon `App.ico`, bundled CPython + Flask + frontend).
Runtime data is created next to the EXE (`data/app.db`, `data/logs/app.log`, `data/browser_profile/`).

## 4. Features

### Companion chat

- Six-stage dialogue state machine: **listen → reflect → empathize → explore → suggest → resources**;
  the stage track is visible above the conversation and advances with each turn.
- Every reply is produced offline from bilingual templates; the *reflect* stage quotes the user's own words.
- Per-message chips show sentiment score, detected intent + confidence, risk level and stage.
- Crisis banner appears automatically (hotline buttons are `tel:` links) and the turn is stored as a risk event.
- "Start a new conversation" resets the state machine.

### Mood journal

- 1–5 check-in with topic tags and a free-text note.
- EMA (exponential moving average, α = 0.35) trend line plus raw score distribution bar chart.
- Stats: count, average, best/worst, direction (improving / declining / stable), most frequent tags.

### Exercises

- CBT three-column worksheet (situation / automatic thought / balanced response) with a list of eight
  cognitive distortions, saved rows and a "questions that loosen the thought" checklist.
- 4-7-8 breathing timer: animated ring, phase countdown, 4 rounds, completion is logged.
- 5-4-3-2-1 grounding exercise and four everyday practices.

### Resources

- Six crisis hotlines (China / international) with click-to-call.
- Eight psychoeducation articles (anxiety, sleep, low mood, self-criticism, relationships, breathing science,
  when to seek help, supporting a friend), mindfulness scripts, five self-help rules, and the boundary statement.

### Administration

- Users (CRUD, reset password, enable/disable), audit log with CSV export, analytics dashboard,
  and **risk events** (`GET /api/engine/risk?all=1`) with level distribution and per-day counts.

## 5. How AI is applied (course requirement mapping)

| Method                     | Code location                                                                         | Input → Output                                                                     |
|----------------------------|---------------------------------------------------------------------------------------|------------------------------------------------------------------------------------|
| Sentiment lexicon analysis | `domain/engine.py` → `chat()` calling `core.ai_logic.sentiment_analyze`               | one utterance → `{score: -1..1, label, hits[]}` with negation/intensifier handling |
| Multinomial Naive Bayes    | `INTENT_CORPUS` + `INTENT_MODEL` + `classify_intent()` (`core.mini_ai.naive_bayes_*`) | tokenised utterance → intent label, confidence, full class distribution            |
| Dialogue state machine     | `STAGES`, `STAGE_META`, `_next_stage()`, `SESSIONS`                                   | (turn, intent, risk) → next stage id + templates                                   |
| Multi-factor risk scoring  | `HIGH_RISK_TERMS` / `MEDIUM_RISK_TERMS` / `PROTECTIVE_TERMS`, `assess_risk()`         | utterance + sentiment + negative streak → `{score 0..1, level, reasons[]}`         |
| EMA mood trend             | `_mood_points()` with `MOOD_ALPHA = 0.35`                                             | check-in series → smoothed curve + trend direction                                 |

Why these are "real" algorithms: the NB model computes priors and Laplace-smoothed likelihoods from a
labelled bilingual corpus (and returns a probability distribution, not a fixed branch); the risk score is a
weighted combination of independent evidence with explicit reasons; EMA is a recursive filter, not a mean.

## 6. HTTP API

| Method & path                    | Purpose                                                                           |
|----------------------------------|-----------------------------------------------------------------------------------|
| `POST /api/engine/chat`          | `{message, session_id}` → reply (EN/ZH), stage, sentiment, intent, risk, hotlines |
| `POST /api/engine/session/reset` | restart the state machine                                                         |
| `POST /api/engine/mood`          | `{score 1-5, tags[], note}` → saved check-in + EMA                                |
| `GET /api/engine/mood?days=30`   | points, labels, EMA, stats, score scale                                           |
| `GET /api/engine/mood/tags`      | bilingual preset tags                                                             |
| `GET /api/engine/exercises`      | CBT worksheet, breathing phases, grounding steps, practices                       |
| `POST /api/engine/exercise/log`  | `{type, duration, entry}` → practice log                                          |
| `GET /api/engine/resources`      | hotlines, articles, mindfulness scripts, self-help, disclaimer                    |
| `GET /api/engine/risk[?all=1]`   | own risk events (admin: all + level/day statistics)                               |
| `GET /api/records?kind=chat      | mood                                                                              |risk_event` | history lists (shared core API) |
| `/api/admin/*`                   | shared user / audit / stats administration                                        |

## 7. Safety design (why the boundaries are enforced in code)

1. `HOTLINES` are returned whenever the risk level is `high` or `critical`; the UI cannot hide them.
2. Every chat response carries `disclaimer_en` / `disclaimer_zh`; the chat page also shows a permanent
   boundary strip, so the limitation is visible even before the first message.
3. Risk events are persisted (`kind="risk_event"`) with level, score, reasons and a truncated preview,
   giving an auditable safety trace without storing more personal text than necessary.
4. Asking about suicide never triggers a refusal to talk: the protocol is "acknowledge, stay concrete,
   give a human contact, encourage proximity to another person".

## 8. Project layout

```
08_mind_companion/
  app.py                entry point + META + seed accounts
  core/                 shared infrastructure (store, server, launcher, mini_ai, ai_logic)
  domain/engine.py      dialogue engine, risk scoring, mood EMA, exercises/resources, routes
  web/                  index.html, app.js, style.css, base.css, ui.js, vue.global.prod.js
  dist/MindCompanion.exe
```

## 9. Troubleshooting

- **Window does not open**: Edge/Chrome missing → falls back to the default browser; open the URL manually.
- **Port busy**: the launcher reuses the port if it is this app, otherwise scans the next 29 ports
  (the chosen port is written to `data/logs/app.log`).
- **Antivirus flags the EXE**: add an exclusion; the binary is unsigned but contains only CPython and this code.
- **Forgot the admin password**: stop the app, delete `data/app.db` and restart (seed accounts are recreated).

## 10. Note on the assignment

The AI methods are implemented from scratch with the standard library plus the shared `core` modules.
There is no network call at runtime: lexicon, corpus, hotlines and articles are all built into the source.
