# Personalized Exercise Generator — AI Introduction Final Practice (Project 03)

Generate the next question at exactly the right difficulty. The app estimates the learner's ability θ
with a 2PL item-response model, serves the item with maximum Fisher information, updates mastery with
exponential smoothing, and schedules review with the SM-2 spaced-repetition algorithm.

Everything runs offline: no LLM API, no CDN, no telemetry. The only Python dependency is Flask.

## 1. Demo accounts

| Role  | Username  | Password       |
|-------|-----------|----------------|
| Admin | `admin`   | `Admin@2026`   |
| User  | `student` | `Student@2026` |

Registration is open on the sign-in screen. Administrators can create, disable, reset and delete
accounts; the last active administrator is protected.

## 2. Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + HTTP server on 0.0.0.0:17833
.\.venv\Scripts\python app.py --web    # web server only
```

Open <http://127.0.0.1:17833/>. Closing the desktop window does not stop the backend.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\ExerciseGenerator.exe`. Runtime data (SQLite, logs, Edge profile) is created next to the
EXE in `data/`, or in `%LOCALAPPDATA%\AI101FinalPractice\ai101_03_exercise_generator\` when that folder
is read-only.

## 4. Features

### Student side

- **Generator panel**: chapter (neural-network basics / CNN / RNN / Transformer / reinforcement
  learning), question types (multiple choice / fill-in / coding), difficulty (easy / mixed / hard) and
  set size (3 / 5 / 8). The panel shows the current θ, mastery and the target success rate.
- **Adaptive answerer**: one question at a time with a progress bar, four options for MCQ, a numeric
  input for fill-in items and a code box for coding items. After submitting you see correctness,
  θ before → after, mastery before → after, the expected answer, an explanation, the SM-2 due date,
  and — most importantly — *why* the next item became harder or easier.
- **Result page**: θ curve (one point per question, starting from the initial estimate), served-item
  difficulty bars, per-question table, accuracy, θ start / end.
- **Progress page**: average θ, average mastery, answer count, cumulative accuracy curve, mastery bars
  and θ chips per chapter, weakest-chapter recommendation, recent answers.
- **Review plan**: SM-2 cards with interval, ease factor, streak, next review date, days left and a
  due-now badge; the table is sorted by urgency.
- **History**, settings (password change, language, theme, feedback), Markdown-free JSON records.

### Administrator console

- **Item bank statistics**: the 30 parameterised templates with theoretical `b`/`a`, attempt counts,
  empirical p-values and the `b` implied by `log((1-p)/p)`; charts for templates per chapter, per type
  and the difficulty distribution.
- User management (CRUD, disable, reset, delete), audit log with CSV export, analytics dashboard.

## 5. AI methods (course requirement mapping)

| Method                                                 | Code location                                      | Input → Output                                                                             |
|--------------------------------------------------------|----------------------------------------------------|--------------------------------------------------------------------------------------------|
| IRT 2PL response function                              | `domain/engine.py` → `irt_probability()`           | θ, difficulty b, discrimination a → P(correct)                                             |
| Fisher information                                     | `irt_information()`                                | θ, b, a → `a²P(1-P)` (item information)                                                    |
| Ability estimation (online MLE step)                   | `update_theta()`                                   | θ, correctness, a, b → new θ (clamped to ±3)                                               |
| CAT item selection                                     | `select_template()`, `next_question()`             | θ, target success rate, chapter, type → best template                                      |
| Decision policy (type rotation + topic de-duplication) | `select_type()`, `select_template()`               | Session state → question type and topic of the next item                                   |
| Knowledge tracing (EMA)                                | `mastery_update()`                                 | previous mastery, correctness → new mastery                                                |
| SM-2 spaced repetition                                 | `sm2_update()`                                     | card (ease, reps, interval), correctness → next interval, ease, due date                   |
| Parameterised item generation                          | `TEMPLATES` (30 generators) and `build_question()` | random seed → bilingual stem, options, answer, explanation                                 |
| Rule-based grading                                     | `grade_item()`                                     | item + answer → correctness + grading note (index / numeric tolerance / regex equivalence) |
| Empirical item calibration                             | `bank()`                                           | all attempt records → p-value per template, empirical b                                    |

Why it is real adaptivity: after each answer the θ update changes the item pool scoring, and the next
item is chosen by maximising `I(θ) − 2·max(0, |P(θ) − target| − 0.12)`. The target success rate itself
moves with a one-up / one-down staircase — a correct answer lowers the target by 0.15 (so the next item
is harder), a wrong answer raises it by 0.15 (so the next item is easier). A correct answer therefore
raises θ, the target success rate falls, and the served item gets harder; the UI prints both the
predicted success probability and the IRT difficulty `b`, so the mechanism can be checked. Because the
question types rotate, `b` can also move when a different item pool is used; the feedback panel states
this explicitly.

## 6. HTTP API

| Method & path                                                                       | Body / query                            | Purpose                                                              |
|-------------------------------------------------------------------------------------|-----------------------------------------|----------------------------------------------------------------------|
| `GET /api/engine/chapters`                                                          | –                                       | chapters, knowledge points, templates per type, θ and mastery        |
| `POST /api/engine/generate`                                                         | `{chapter, types[], difficulty, count}` | creates a session, returns the first item + selection rationale      |
| `POST /api/engine/check`                                                            | `{session_id, qid, answer}`             | grades, updates θ / mastery / SM-2, returns next item or the summary |
| `GET /api/engine/progress`                                                          | –                                       | θ and mastery per chapter, accuracy curve, recommendation            |
| `GET /api/engine/review`                                                            | –                                       | SM-2 review cards with due dates                                     |
| `GET /api/engine/bank`                                                              | –                                       | administrator-only item bank statistics                              |
| `GET /api/records?kind=exercise_attempt`, `DELETE /api/records/<id>`                | –                                       | answer history                                                       |
| `POST /api/auth/login`, `/register`, `/logout`, `/password`                         | –                                       | shared authentication                                                |
| `GET/POST/PATCH/DELETE /api/admin/users...`, `/api/admin/audit`, `/api/admin/stats` | –                                       | administration                                                       |
| `GET /api/health`, `/api/meta`                                                      | –                                       | liveness probe and metadata                                          |

All business responses use `{"ok": true, "data": ...}`; errors return `{"ok": false, "error": "..."}`
with a 4xx status.

## 7. Project layout

```
03_exercise_generator/
  app.py                  entry point, META (name/slogan/port/methods), seed accounts
  core/                   shared infrastructure (store, Flask factory, launcher, mini_ai, ai_logic)
  domain/engine.py        30 item templates, IRT, CAT, EMA, SM-2, grading, routes
  web/app.js              Vue 3 single-page app (generator, answerer, results, progress, review, admin)
  web/style.css           project styles (options, code input, feedback, chapter cards, responsive)
  web/index.html          SPA shell
  build.ps1 / App.ico     packaging
  README.md / README.zh-CN.md
```

## 8. Troubleshooting

- **“session not found”** — sessions live in server memory; restarting the backend invalidates them.
  Generate a new set.
- **“this question was already answered”** — the same item id was submitted twice (double click).
  Reload the page and continue with the next item.
- **Coding answers are marked wrong** — the grader accepts several equivalent forms; check the
  expected answer shown in the feedback block and keep it to a single expression.
- **p-values stay empty in the item bank** — they are computed from real answers; answer some
  questions with a non-admin account first.
- **Window does not open** — Edge/Chrome missing; open `http://127.0.0.1:17833/` manually.
- **Port already used** — the launcher reuses the port when this app owns it, otherwise scans the next
  29 ports; the actual port is written to `data/logs/app.log`.
- **Forgot the admin password** — stop the app, delete `data/app.db` (data loss) and restart.

## 9. Design notes

- Success probability is always displayed, so adaptivity is auditable rather than a black box.
- The item bank is generated from parameterised templates instead of a fixed list, which is why the
  same template can reappear with different numbers in a later session.
- The SM-2 quality mapping is deliberately simple (recall = 4, miss = 2) so the interval arithmetic
  stays traceable in the review table.
