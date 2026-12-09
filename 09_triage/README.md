# Smart Triage — AI Introduction Final Practice (Project 09)

An offline triage assistant: free-text symptoms are classified into one of eight departments, an ID3
decision tree grades the urgency, red-flag symptoms immediately override everything to the emergency
department, and an M/M/c queueing model estimates the wait for each department.

- **Backend**: Python 3.11+ / Flask, SQLite, pure-Python algorithms (no scikit-learn, no LLM API).
- **Frontend**: Vue 3 (local `vue.global.prod.js`), SVG charts, EN/ZH switch.
- **Desktop + web in one binary**: the EXE serves `0.0.0.0:17839` and opens a chromeless Edge window.

## 1. Demo accounts

| Role   | Username  | Password       |
|--------|-----------|----------------|
| Admin  | `admin`   | `Admin@2026`   |
| Member | `student` | `Student@2026` |

Registration is open on the sign-in screen; administrators manage accounts in the console.

## 2. Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only
```

Open <http://127.0.0.1:17839/>.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\TriageAssistant.exe` (~12–18 MB, icon `App.ico`, bundled CPython + Flask + frontend).

## 4. Features

### Triage

- Input: symptom text (3–1200 chars), age, duration in days, self-rated severity 1–10.
- Five built-in example cases (chest pain, child fever, itchy rash, menstrual pain, sore throat).
- Result card: primary department with confidence, urgency badge, estimated queue wait, utilisation,
  queue + consultation time; two alternatives with their own wait estimates.
- Department probability bar chart (primary highlighted), matched symptom terms, detected red flags,
  the actual decision-tree path the sample took (feature, value, threshold, direction), and the rule set
  the tree learned.
- Red-flag banner for emergencies; copy summary and JSON export.

### Departments & queues

- Eight cards with λ (arrivals/hour), μ (patients/hour/window), c (open windows), utilisation bar,
  average queue length, waiting probability and a plain-language note.
- Wait comparison bar chart; the busiest department is highlighted.
- Model transparency panel: NB vocabulary size, corpus size, class count and the exported decision-tree rules.
- Administrators can edit λ/μ/c per department (persisted in SQLite kv, `POST /api/engine/queue`).

### History, settings, administration

- Triage history with department/urgency badges, summarised conclusions, deletion and department distribution.
- Account, password change, language/theme, feedback.
- Admin: user CRUD, audit log + CSV export, analytics dashboard (shared `/api/admin/*`).

## 5. How AI is applied (course requirement mapping)

| Method                    | Code location                                                        | Input → Output                                                                                                                  |
|---------------------------|----------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------|
| Multinomial Naive Bayes   | `DEPT_CORPUS`, `DEPT_MODEL`, `classify_department()`                 | tokenised symptom text → posterior probability over 8 departments (softmax over log-likelihoods), plus matched vocabulary terms |
| ID3 decision tree         | `TREE_ROWS`, `decision_tree_fit`, `assess_urgency()`, `_tree_path()` | `[age, duration, severity, red_flags, fever, worsening]` → urgency label 0–3 plus the exact decision path                       |
| M/M/c queueing (Erlang-C) | `queue_stats()` calling `core.ai_logic.mmc_queue`                    | (λ, μ, c) → utilisation ρ, P(wait), waiting minutes, queue length, stability flag                                               |
| Rule engine (red flags)   | `RED_FLAGS`, `detect_red_flags()`                                    | symptom text → matched red flags; any hit forces urgency = emergency and department = emergency                                 |

Why these are "real" algorithms: the NB model estimates class priors and Laplace-smoothed token
likelihoods from 96 labelled bilingual complaints and returns a normalised distribution; the tree is grown
by maximising information gain (entropy) and is exported as human-readable rules; Erlang-C is the analytic
M/M/c formula, so wait times react to λ, μ and c instead of being hard-coded numbers.

Safety ordering is explicit in `run_triage()`: red flags are evaluated **before** the statistical result is
accepted, and `assess_urgency()` overrides the tree leaf when a red flag is present.

## 6. HTTP API

| Method & path                  | Purpose                                                                                          |
|--------------------------------|--------------------------------------------------------------------------------------------------|
| `POST /api/engine/triage`      | `{symptoms, age, duration_days, severity}` → department, urgency, queue, evidence, tree path     |
| `GET /api/engine/departments`  | 8 departments with queue metrics, average wait, busiest department                               |
| `POST /api/engine/queue`       | `{department_id, arrival_rate, service_rate, servers, save}` → M/M/c metrics (admin can persist) |
| `GET /api/engine/history`      | own triage history + department distribution                                                     |
| `GET /api/engine/redflags`     | red-flag catalogue                                                                               |
| `GET /api/engine/model`        | tree rules, feature names, vocabulary size, classes                                              |
| `GET /api/records?kind=triage` | raw records (shared core API)                                                                    |
| `/api/admin/*`                 | shared user / audit / stats administration                                                       |

## 7. Project layout

```
09_triage/
  app.py                entry point + META + seed accounts
  core/                 shared infrastructure (store, server, launcher, mini_ai, ai_logic)
  domain/engine.py      department corpus, NB, decision tree, M/M/c, routes
  web/                  index.html, app.js, style.css, base.css, ui.js, vue.global.prod.js
  dist/TriageAssistant.exe
```

## 8. Troubleshooting

- **Window does not open**: Edge/Chrome missing → falls back to the default browser; open the URL manually.
- **Port busy**: the launcher reuses the port if it is this app, otherwise scans the next 29 ports.
- **Queue estimate shows "—"**: utilisation ρ ≥ 1, i.e. demand exceeds capacity; add windows (c) or raise μ.
- **Antivirus flags the EXE**: add an exclusion; the binary is unsigned but contains only CPython and this code.

## 9. Note on the assignment

There is no network access at runtime: the department corpus, red-flag lexicon and queue parameters are all
built into the source, and every suggestion is accompanied by the numbers that produced it.
