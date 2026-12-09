# Code Tutor Agent — AI Introduction Final Practice (Project 01)

An offline, full-stack teaching agent that diagnoses Python/JS/C submissions and guides the student
with Socratic hints instead of leaking the answer.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), pure-Python AI algorithms (no scikit-learn, no network).
- **Frontend**: Vue 3 (local `vue.global.prod.js`), hand-written SVG charts, bilingual EN/ZH.
- **Desktop + Web in one binary**: the packaged EXE starts the HTTP server on `0.0.0.0:17831` and opens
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
# from this folder
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only (no window)
```

Open <http://127.0.0.1:17831/> locally, or `http://<LAN-IP>:17831/` from another device on the LAN.
The server always binds `0.0.0.0`, so the web edition is reachable without extra flags.

## 3. Build the single-file EXE

```powershell
powershell -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\CodeTutor.exe` (~12–18 MB). It embeds CPython, Flask, the AI modules, the Vue frontend and
`App.ico`. Double-click it on a clean Windows 10/11 machine — no Python, Node or VC++ runtime needed.
Runtime data is created next to the EXE:

```
data/
  app.db            SQLite database (users, sessions, audit, records)
  logs/app.log      rotating log
  browser_profile/  dedicated Edge profile for the desktop window
```

If the EXE folder is read-only (e.g. `Program Files`), data automatically moves to
`%LOCALAPPDATA%\AI101FinalPractice\ai101_01_code_tutor\`.

## 4. Features

### Student workspace

- Paste code + traceback, or load one of five built-in cases (NameError, IndexError, off-by-one,
  ZeroDivisionError, nested-loop TLE).
- Diagnosis cards with severity, concept mapping and evidence; a code-quality score ring and a
  logistic-regression **failure-risk** estimate.
- Three-level hints that unlock one at a time: observation → concept → exact line.
- Code metrics (LOC, cyclomatic complexity, loop depth, comment ratio, longest function),
  suggested test cases, JSON report export.
- Concept map with mastery bars; adaptive MCQ/fill/coding practice; per-answer explanations.
- Bilingual UI (English default, one-click 中文), dark/light theme, password change, feedback.

### Administrator console

- User CRUD with role control, account disable, password reset, last-admin protection.
- Audit log (login/logout, analyses, admin actions) with CSV export.
- Analytics dashboard: user counts, record counts, audit totals, action distribution chart, uptime.

## 5. How AI is applied (course requirement mapping)

| Method                             | Where it is used                                                                                                       |
|------------------------------------|------------------------------------------------------------------------------------------------------------------------|
| Predicate logic / production rules | `DIAGNOSIS_RULES` in `domain/engine.py`: `IF exception(type, message) AND code feature THEN concept + teaching advice` |
| Expert system                      | 12-concept knowledge base with prerequisite-aware hints                                                                |
| AST static analysis                | `ast.parse` → functions, names, branches, loop depth, McCabe complexity                                                |
| Naive Bayes                        | `tokenize` + multinomial NB classifies the log as syntax / runtime / logic / environment                               |
| Logistic regression                | 5-feature model predicts the probability that the submission still fails                                               |
| Knowledge tracing                  | Exponential moving average updates mastery per concept after analyses and answers                                      |
| Heuristic planning                 | Hint ladder and next-concept recommendation (weakest first)                                                            |
| NLP                                | Tokenizer, keyword intent detection, bilingual template generation                                                     |

Everything runs locally: there is no LLM API call, no telemetry, no internet dependency.

## 6. Project layout

```
01_code_tutor/
  app.py                  entry point + metadata + seed accounts
  core/                   shared infrastructure
    store.py              SQLite: users, sessions, audit, records, kv
    server.py             Flask factory: auth, admin API, static hosting
    launcher.py           single-instance, threaded server, Edge app window
    mini_ai.py            ML/DL algorithms (regression, trees, SVM, GMM, MLP, CNN, attention)
    ai_logic.py           search, games, logic, KG, causal, TF-IDF, RL
  domain/engine.py        Code Tutor business logic + routes
  web/                    index.html, app.js, style.css, base.css, ui.js, vue.global.prod.js
  build.ps1 / app.spec    packaging
  README.md / README.zh-CN.md
```

## 7. HTTP API (selected)

| Method & path                                    | Purpose                                             |
|--------------------------------------------------|-----------------------------------------------------|
| `POST /api/auth/login`                           | `{username,password}` → `{token,user}`              |
| `GET /api/auth/me`                               | current user + recent records                       |
| `POST /api/engine/analyze`                       | `{code,error_log,language}` → full diagnosis report |
| `POST /api/engine/chat`                          | `{message,code,error_log,lang}` → Socratic reply    |
| `GET /api/engine/concepts`                       | concept list + mastery                              |
| `GET /api/engine/exercises?concept=&difficulty=` | generated questions                                 |
| `POST /api/engine/exercises/check`               | grade one answer, update mastery                    |
| `GET/POST/PATCH/DELETE /api/admin/users...`      | administrator user management                       |
| `GET /api/admin/audit`, `/api/admin/stats`       | audit and analytics                                 |
| `GET /api/health`                                | liveness probe used by the single-instance launcher |

## 8. Troubleshooting

- **Window does not open**: Edge/Chrome missing → the app falls back to the default browser.
  The server keeps running; open `http://127.0.0.1:17831/` manually.
- **Port already used**: the launcher reuses the port if it is this app (single instance), otherwise
  scans the next 29 ports. The actual port is written to `data/logs/app.log`.
- **Antivirus flags a PyInstaller EXE**: add an exclusion; the binary is unsigned but contains only
  the bundled Python runtime and this project's code.
- **Forgot admin password**: stop the app, delete `data/app.db` (data loss) and restart — seed accounts
  are recreated. Prefer creating a second admin account in advance.

## 9. Academic integrity note

The tutor deliberately refuses to output a complete solution. This is a design requirement of the
assignment (“locate the problem and give teaching suggestions, not the answer”), implemented in
`tutor_reply()` via the `answer` intent guard.
