# Elder Care Companion — AI Introduction Final Practice (Project 21)

An offline companion robot for community eldercare: an elder-friendly interface, medication reminders
with voice, a dialect-aware chat that classifies intent with Naive Bayes, a one-press emergency call,
health check-ins with trends, and a read-only family view.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), pure-Python AI algorithms (no scikit-learn, no network).
- **Frontend**: Vue 3 (local `vue.global.prod.js`), hand-written SVG charts, bilingual EN/ZH,
  large type, high contrast, 48 px minimum touch targets, offline speech synthesis.
- **Desktop + Web in one binary**: the packaged EXE starts the HTTP server on `0.0.0.0:17851` and opens
  a chromeless Edge/Chrome app window. Closing the window does **not** stop the backend.

## 1. Demo accounts

| Role  | Username  | Password       |
|-------|-----------|----------------|
| Admin | `admin`   | `Admin@2026`   |
| User  | `student` | `Student@2026` |

Registration is open on the sign-in screen; new accounts get the `user` role.
Administrators can create, disable, reset and delete accounts (the last active admin is protected).

## 2. Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only (no window)
```

Open <http://127.0.0.1:17851/> locally, or `http://<LAN-IP>:17851/` from another device.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\ElderCare.exe` (~12–18 MB). Runtime data lives next to the EXE
(`data/app.db`, `data/logs/app.log`, `data/browser_profile/`).

## 4. Features

### Home

- Oversized clock and date, time-aware greeting ("Good morning, Zhang Guifang"), age, room and conditions.
- Four large quick tiles: medication, chat, health check-in, emergency call.
- Today's medication timeline with "mark as taken"; the next reminder time; a red SOS panel.

### Medication reminders

- Full CRUD (name, dose, times, frequency, note) with validation of `HH:MM` times, at most four per day.
- Frequency options: once a day, twice a day, three times a day, every other day.
- The backend computes the next due time; the front end polls every 15 seconds, and when the clock
  reaches a scheduled minute it shows a full-screen pop-up and speaks the reminder
  (`speechSynthesis`, offline).

### Chat

- Dialect normalisation first: Wu (侬好/困觉/晓得), Southwest Mandarin (啥子/莫得/巴适),
  Cantonese (唔该/冇/点解), northern colloquialisms (俺/咋/唠嗑) → standard Mandarin,
  with every hit shown in the bubble.
- Naive Bayes intent classification over six intents (greeting, medication, discomfort, help,
  small talk, emergency), with the full probability distribution drawn as bars.
- A safety rule layer on top of the model: emergency vocabulary (摔倒/胸痛/喘不上气/救护车…)
  always wins, and medication vocabulary corrects a mis-classified "chat".
- Replies are short, warm, and read aloud; negative sentiment adds a comforting opening sentence.
  Quick-question chips include one dialect example.

### Emergency call (SOS)

- Big red button → confirmation dialog → backend record → emergency card with contacts,
  registered location, next-step instructions, hotline, and the call history.

### Health check-in

- Blood pressure (systolic/diastolic), sleep hours, mood, free-text note, with range validation.
- Rule-based grading (blood pressure category, sleep category) and 3–4 bilingual suggestions.
- Trend charts for systolic pressure and sleep, averages, and the recent record table.

### Family view and administration

- Family view: resident card, contacts, last seven check-ins, recent conversations, SOS history.
- Admin: resident CRUD (add / edit / delete, at least one must remain), user management,
  audit log with CSV export, analytics dashboard.

## 5. How AI is applied (course requirement mapping)

| Method                         | Where                                                          | Input → Output                                  |
|--------------------------------|----------------------------------------------------------------|-------------------------------------------------|
| Dialect keyword mapping        | `DIALECT_MAP`, `normalize_dialect()`                           | dialect sentence → standard Mandarin + hit list |
| Naive Bayes classification     | `TRAINING`, `NB_MODEL`, `intent_scores()`, `classify_intent()` | message → 6-class probability distribution      |
| Rule engine (safety overrides) | `EMERGENCY_WORDS`, `MED_WORDS` in `classify_intent()`          | message → forced intent + fired rules           |
| Timer scheduling               | `_next_due()`, `next_reminder_time()`, `due_medication_text()` | medication plan → next due time and due items   |
| Lexicon sentiment analysis     | `build_chat_reply()` via `sentiment_analyze()`                 | message → score, used to soften the reply       |
| Rule-based health grading      | `bp_category()`, `sleep_category()`, `checkin_advice()`        | vitals → category + advice list                 |

Everything runs locally: no LLM API call, no telemetry, no internet dependency. All health statements
are explicitly marked as reference only, not medical advice.

## 6. HTTP API (selected)

| Method & path                                    | Purpose                                                                    |
|--------------------------------------------------|----------------------------------------------------------------------------|
| `POST /api/auth/login`                           | `{username,password}` → `{token,user}`                                     |
| `GET /api/engine/profile`                        | resident profile, medication, today's schedule, recent check-ins, SOS      |
| `POST /api/engine/chat`                          | `{message}` → normalized text, dialect hits, intent + probabilities, reply |
| `GET /api/engine/meds`                           | medication list + today's schedule + next reminder                         |
| `POST /api/engine/meds`                          | `{name,dose,times[],frequency,note}` → created reminder                    |
| `PATCH /api/engine/meds/<id>`                    | update one reminder                                                        |
| `DELETE /api/engine/meds/<id>`                   | delete one reminder                                                        |
| `POST /api/engine/sos`                           | `{reason}` → emergency card (contacts, location, steps)                    |
| `POST /api/engine/checkin`                       | `{systolic,diastolic,sleep_hours,mood,note}` → grading, advice, trend      |
| `GET /api/engine/checkin`                        | records, trend series, averages                                            |
| `GET /api/engine/family`                         | family view data                                                           |
| `GET/POST/PATCH/DELETE /api/engine/residents...` | admin resident management                                                  |
| `GET/POST/PATCH/DELETE /api/admin/users...`      | administrator user management                                              |
| `GET /api/admin/audit`, `/api/admin/stats`       | audit log and analytics                                                    |
| `GET /api/health`                                | liveness probe used by the single-instance launcher                        |

## 7. Project layout

```
21_elder_care/
  app.py                  entry point + metadata + seed accounts
  core/                   shared infrastructure
  domain/engine.py        dialect mapping, intent model, rules, scheduling, routes
  web/                    index.html, app.js, style.css, base.css, ui.js, vue.global.prod.js
  build.ps1               packaging
  README.md / README.zh-CN.md
```

## 8. Troubleshooting

- **No window**: Edge/Chrome missing → falls back to the default browser; open `http://127.0.0.1:17851/`.
- **No voice**: the browser may block speech until the first click; press any button once.
- **Port busy**: the launcher reuses the port when it is this app, otherwise scans the next 29 ports
  (see `data/logs/app.log`).
- **Forgot admin password**: stop the app, delete `data/app.db` (data loss) and restart.

## 9. Notes on the data

The six seeded residents, their contacts, medication times and the emergency escalation are
**simulated demo data**. The platform never calls a real phone number; "notifying the family"
is a demonstration of the workflow.
