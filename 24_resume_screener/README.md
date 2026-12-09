# Resume Screener & Interviewer — AI Introduction Final Practice (Project 24)

An offline recruiting assistant. Paste one job description and up to six resumes; the app parses both
sides, scores five dimensions, ranks the candidates, explains the recommendation with a decision tree,
then turns the gaps into an eight-question mock interview with rubric scoring.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), pure-Python AI algorithms (no scikit-learn, no network).
- **Frontend**: Vue 3 (local `vue.global.prod.js`), hand-written SVG charts, bilingual EN/ZH.
- **Desktop + web in one binary**: the EXE serves `0.0.0.0:17854` and opens a chromeless Edge/Chrome window.
  Closing the window does **not** stop the backend.

## 1. Demo accounts

| Role  | Username  | Password       |
|-------|-----------|----------------|
| Admin | `admin`   | `Admin@2026`   |
| User  | `student` | `Student@2026` |

Registration is open on the sign-in screen. Administrators can create, disable, reset and delete accounts
(the last active admin is protected).

## 2. Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only
```

Open <http://127.0.0.1:17854/>. The server binds `0.0.0.0`, so `http://<LAN-IP>:17854/` works too.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\ResumeScreener.exe` (single file, icon embedded, CPython + Flask + frontend inside).

## 4. Features

### Screening workspace

- **Inputs**: JD textarea and up to six resume blocks (name + text). One click loads the sample JD and six
  sample resumes (strong / medium / career-changer / fresh graduate / data profile / weak).
- **JD parsing**: required skills with frequency weights, education requirement, years requirement and the
  top keywords are displayed so the user sees exactly what the matcher uses.
- **Ranking table**: rank, total score, five-dimension mini bars, a rubric-based recommendation
  (strong yes / yes / maybe / no) and per-row actions.
- **Candidate detail**: parsed profile (email, phone, years, degree, TF-IDF cosine), five-dimension bar
  chart, matched vs missing requirements, strengths/gaps sentences, project list, the exact decision-tree
  path and whether the tree agrees with the rubric.
- **Transparency**: the five dimension weights and the first decision-tree rules are printed on screen.
- **Exports**: ranking CSV and a JSON report (screening + interview scorecard).

### Interview room

- Eight questions generated from the gap analysis: five technical (strongest skill, missing skill, system
  design, debugging, evidence of impact) and three behavioural (conflict, failure, motivation).
- Chat-style interview: one question at a time, answer in the composer, receive a 1–5 score with the four
  rubric bars (coverage, length, structure, specificity), strengths, improvements and a follow-up probe.
- Scorecard: average, technical average, behavioural average, verdict and a per-question bar chart.
- Restart, finish early, and delete history records.

### Administrator console

- User CRUD, audit log with CSV export, analytics dashboard with action distribution.

## 5. How AI is applied (course requirement mapping)

| Method                                       | Where                                                        | Input → output                                             |
|----------------------------------------------|--------------------------------------------------------------|------------------------------------------------------------|
| TF-IDF (shared vocabulary over JD + resumes) | `screen()` via `core.ai_logic.tfidf_fit`                     | documents → L2-normalised vectors                          |
| Cosine similarity                            | `score_candidate()` via `core.ai_logic.cosine`               | JD vector vs resume vector → 0..1 semantic fit             |
| Lexicon + regex information extraction       | `extract_skills/degree/years/projects/contact`               | raw text → structured profile                              |
| Weighted rubric scoring                      | `score_candidate()`, `WEIGHTS`                               | five features → 0..100 total                               |
| ID3 decision tree                            | `train_decision_tree()` via `core.mini_ai.decision_tree_fit` | five quantised scores → recommendation class (cross-check) |
| Rule export for explainability               | `tree_to_rules()` + `_tree_path()`                           | tree → IF-THEN rules and per-candidate path                |
| Template NLG                                 | `generate_questions()`                                       | gaps → eight bilingual questions                           |
| Answer scoring rubric                        | `score_answer()`                                             | answer + expected keywords → 1..5 + breakdown              |
| Keyword extraction                           | `extract_keywords()` via `core.ai_logic`                     | JD text → top terms                                        |

Everything runs locally: no LLM API call, no telemetry, no internet dependency.

## 6. Project layout

```
24_resume_screener/
  app.py                  entry point + META + seed accounts
  core/                   shared infrastructure
  domain/engine.py        skill lexicon, parsing, scoring, decision tree, interview, routes
  web/                    index.html, app.js, style.css, base.css, ui.js, vue.global.prod.js
  build.ps1               PyInstaller packaging
  README.md / README.zh-CN.md
```

## 7. HTTP API

| Method & path                               | Purpose                                                                          |
|---------------------------------------------|----------------------------------------------------------------------------------|
| `POST /api/engine/screen`                   | `{jd, resumes:[{name,text}]}` → ranking, scores, gaps, tree rules                |
| `POST /api/engine/questions`                | `{jd, resume_text, name}` → eight questions + gap summary                        |
| `POST /api/engine/interview`                | `{action:"start"\|"answer"\|"summary", ...}` → greeting, rubric score, scorecard |
| `GET /api/engine/history`                   | current user's screenings and interviews                                         |
| `POST /api/auth/login`, `GET /api/auth/me`  | authentication                                                                   |
| `GET/POST/PATCH/DELETE /api/admin/users...` | user management                                                                  |
| `GET /api/admin/audit`, `/api/admin/stats`  | audit and analytics                                                              |
| `GET /api/health`                           | liveness probe used by the single-instance launcher                              |

All responses are `{"ok": true, "data": ...}`; errors are `{"ok": false, "error": "..."}` with a 4xx status.

## 8. Troubleshooting

- **Window does not open**: Edge/Chrome missing → falls back to the default browser; the server keeps running,
  open <http://127.0.0.1:17854/> manually.
- **Port already used**: the launcher reuses the port if it is this app, otherwise scans the next 29 ports;
  the actual port is written to `data/logs/app.log`.
- **Everything scores 0**: the resume must contain recognisable skills, years and education; load the sample
  resumes to see the expected format.
- **Forgot admin password**: stop the app, delete `data/app.db` (data loss) and restart — demo accounts are
  recreated.

## 9. Data notes

- Skill lexicon: 52 canonical skills with English and Chinese aliases (e.g. `js` → JavaScript,
  `机器学习` → machine learning).
- The decision tree is trained at start-up from 800 deterministic synthetic samples (`random.Random(20261208)`)
  on 0.1-quantised features, so the same build always produces the same rules. It is shown as a cross-check
  next to the rubric verdict, together with the exact decision path for each candidate.
- Resumes and JD are stored truncated in the local SQLite database for the history page.
