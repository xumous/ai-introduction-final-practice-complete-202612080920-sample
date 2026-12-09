# Prompt Engineer — AI Introduction Final Practice (Project 30)

An offline prompt-engineering workbench. It takes a fuzzy request, asks **only** for the missing
information across seven slots, then synthesizes a structured prompt, scores it from 0 to 100 and
tells you exactly what to fix.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), pure-Python AI — no LLM API, no network.
- **Frontend**: Vue 3 (local `vue.global.prod.js`), hand-written SVG charts, bilingual EN/ZH.
- **Desktop + Web in one binary**: the EXE serves `0.0.0.0:17860` and opens a chromeless Edge/Chrome
  app window. Closing the window does not stop the backend.

## 1. Demo accounts

| Role  | Username  | Password       |
|-------|-----------|----------------|
| Admin | `admin`   | `Admin@2026`   |
| User  | `student` | `Student@2026` |

Registration is open on the sign-in screen; new accounts get the `user` role. Administrators can
manage users, inspect/export the audit log, view analytics and maintain prompt templates.

## 2. Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only
```

Open <http://127.0.0.1:17860/>.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\PromptEngineer.exe` (~12–18 MB) with `App.ico`, CPython, Flask, the algorithms and the
frontend embedded. Runtime data is created next to the EXE (`data\app.db`, `data\logs\app.log`). If the
folder is read-only the data moves to `%LOCALAPPDATA%\AI101FinalPractice\ai101_30_prompt_engineer\`.

## 4. Features

### Clarification workshop

- Enter a vague request such as *"help me write some code"*; intent recognition classifies it as code
  generation, writing, analysis, summarization, translation, planning or general.
- Seven slots: **goal, context, audience, output format, constraints, examples, success criteria**.
  The assistant asks for missing slots one at a time; answers can be edited or skipped at any time.
- Weighted completion ring and a per-slot status list (filled / missing / skipped).
- Slot values mentioned in the initial request are auto-filled by rules, so the dialogue starts where
  the user already gave information.

### Prompt synthesis

- Structured template: **Role → Task → Context → Input → Output format → Constraints → Examples →
  Self-check list**. Intent-specific role text and checklists.
- Both an English and a Chinese prompt are produced. The preview is editable, copyable, downloadable
  as Markdown, and can be saved to the library at any time.

### Quality scoring

- Five dimensions, weighted into a 0–100 score:
  clarity 25%, completeness 25%, executability 20%, constraints 15%, examples 15%.
- Each dimension has a visible bar; suggestions are generated from the weakest dimensions and from
  unfilled slots.

### Library, history, settings

- Every generation is stored per account (auto-save), can be filtered, opened, copied, saved again or
  deleted; history lists the same generations with score and intent.
- Bilingual UI (English default, one-click 中文), dark/light theme, password change, feedback.

### Administrator console

- Users (create / disable / reset password / delete, last-admin protection), audit log with CSV
  export, analytics dashboard, and prompt-template management (add / delete reusable structures).

## 5. How AI is applied

| Method                         | Where                                        | Input → output                                                                                 |
|--------------------------------|----------------------------------------------|------------------------------------------------------------------------------------------------|
| Naive Bayes intent recognition | `INTENT_MODEL`, `detect_intent()`            | bilingual request text → 7-class intent + probability-like confidence (keyword boost included) |
| Slot-filling dialogue          | `SLOTS`, `create_session()`, `update_slot()` | request + answers → slot states, next question, weighted completion                            |
| Rule-based slot extraction     | `AUTO_RULES`, `auto_fill()`                  | request text → pre-filled format / audience / constraints / examples / success / context       |
| Template synthesis             | `build_blocks()`, `compose_prompt()`         | slots + intent → eight-section prompt in EN and ZH                                             |
| Weighted quality model         | `score_prompt()`                             | prompt + slots → dimension scores and total 0–100                                              |
| Rule-based advice              | `build_suggestions()`                        | weakest dimensions + missing slots → concrete fixes                                            |

Everything runs locally: no LLM API, no telemetry, no internet dependency.

## 6. HTTP API

| Method & path                              | Purpose                                                              |
|--------------------------------------------|----------------------------------------------------------------------|
| `POST /api/auth/login`                     | `{username,password}` → `{token,user}`                               |
| `GET /api/engine/slots`                    | the seven slot definitions                                           |
| `POST /api/engine/session`                 | `{need,lang}` → session, intent, slots, first question               |
| `POST /api/engine/answer`                  | `{session_id,slot,value,skip}` → updated session and next question   |
| `POST /api/engine/generate`                | `{session_id,lang}` → prompt (EN+ZH), score, dimensions, suggestions |
| `POST /api/engine/library`                 | save an edited prompt to the library                                 |
| `GET /api/engine/library`                  | current user's saved prompts                                         |
| `DELETE /api/engine/library/<id>`          | delete an own prompt                                                 |
| `GET /api/engine/history`                  | recent generations                                                   |
| `GET /api/engine/templates`                | reusable templates                                                   |
| `POST/DELETE /api/engine/templates...`     | administrator template management                                    |
| `GET /api/admin/users`, `/audit`, `/stats` | administrator endpoints                                              |
| `GET /api/health`                          | liveness probe used by the launcher                                  |

All responses use `{"ok": true, "data": ...}`; errors use `{"ok": false, "error": "..."}` with a 4xx code.

## 7. Troubleshooting

- **Window does not open**: Edge/Chrome missing → the app falls back to the default browser; open
  `http://127.0.0.1:17860/` manually.
- **Port already used**: the launcher reuses the port if it is this app (single instance), otherwise
  scans the next 29 ports; the actual port is in `data/logs/app.log`.
- **Antivirus flags the PyInstaller EXE**: unsigned binary containing only the bundled runtime and this
  project's code; add an exclusion if needed.
- **Session expired**: clarification sessions live in memory; after restarting the server start a new
  session. Saved prompts and history stay in SQLite.
- **Score stays low**: read the suggestions panel; the usual causes are a vague goal, no output format
  and no constraints.

## 8. Academic integrity note

The workbench does not pretend to be an LLM. It implements the *prompt-engineering process* itself:
clarify, structure, score, iterate. The scoring formula and every suggestion are deterministic and
inspectable in `domain/engine.py`.
