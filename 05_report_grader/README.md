# Lab Report Grader — AI Introduction Final Practice (Project 05)

An offline grading workbench for lab reports. It parses the report structure, statically
analyses the submitted Python code, scores five rubric dimensions with paragraph-level evidence,
calibrates the total with a linear model trained on 20 teacher-scored samples, and assigns a
letter grade with a decision tree.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), pure-Python algorithms (no scikit-learn, no network).
- **Frontend**: Vue 3 (local `vue.global.prod.js`), hand-written SVG charts, bilingual EN/ZH.
- **Desktop + Web in one binary**: the EXE serves `0.0.0.0:17835` and opens a chromeless Edge/Chrome
  app window. Closing the window does **not** stop the backend.

## 1. Demo accounts

| Role  | Username  | Password       |
|-------|-----------|----------------|
| Admin | `admin`   | `Admin@2026`   |
| User  | `student` | `Student@2026` |

Registration is open on the sign-in screen. Administrators can create, disable, reset and delete
accounts, and are the only role allowed to change rubric weights.

## 2. Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only
```

Open <http://127.0.0.1:17835/>.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\ReportGrader.exe` (single file, icon embedded, no Python/Node required on the target
machine). Runtime data (`data/app.db`, `data/logs/app.log`, `data/browser_profile/`) is created next
to the EXE.

## 4. Features

### Grading workspace

- Three-column grading desk: report text, student code, and the result panel side by side.
- Report structure parsing for Purpose / Method / Results / Discussion / Conclusion, with section
  coverage, missing-section warnings and inline heading support (`Purpose: ...`).
- AST analysis: functions, McCabe complexity, loop nesting, comment ratio, docstrings, longest line,
  plus detected anti-patterns (bare `except`, `eval`/`exec`, empty `pass` blocks, missing docstrings,
  over-long functions/lines, low comment ratio) with line numbers.
- Five rubric dimensions (correctness, method, analysis, norm, integrity), each with a 0–100 score,
  a bilingual comment, and up to four evidence quotes pointing at the exact paragraph or code line.
- Total score = rule-weighted score, then **linear-regression calibration** to the teacher's scale;
  the panel shows R², intercept and coefficients.
- Letter grade from an **ID3 decision tree** trained on weighted score, section coverage and code
  quality; the tree is exported to readable IF/THEN rules shown in the UI.
- Personalised suggestions sorted by `(100 − dimension) × weight`, each with a "where to fix" label.
- JSON export and one-click copy of the summary.

### Batch grading

- Paste a JSON array (up to 30 submissions) or load the demo batch; get per-report scores, grade
  distribution chart, average / highest / lowest, and a result table.

### Rubric editor, samples, history

- Sliders for the five weights with automatic normalisation; admin-only save, reset to defaults.
- Sample library: the 20 teacher-scored reports with quality tier, teacher total and five scores.
- History of single and batch runs with delete.

### Bilingual UI

English by default, one-click 中文 in the top-right corner (and in the sidebar/settings).
Dark/light theme, password change, feedback. Administrator console: users, audit (CSV export), analytics.

## 5. How AI is applied (course requirement mapping)

| Method                                  | Code location                                                                                            | Input → Output                                                                                                |
|-----------------------------------------|----------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------|
| AST static analysis                     | `domain/engine.py::analyze_code`, `_loop_depth`, `_annotate_parents`                                     | Python source → `{metrics, functions, issues}` (lines, complexity, comment ratio, patterns with line numbers) |
| Rule-based rubric scoring with evidence | `_score_correctness`, `_score_method`, `_score_analysis`, `_score_norm`, `_score_integrity`, `_evidence` | parsed report + code analysis + similarity → per-dimension `{score, evidence[]}`                              |
| TF-IDF + cosine similarity              | `TFIDF_MODEL = tfidf_fit(...)`, `_similarity`                                                            | report text + 20 samples → `{max, match_id, top[3]}` similarity ranking                                       |
| Linear regression calibration           | `_train_models`, `linear_regression_fit`, `linear_regression_predict`                                    | 20 samples × weighted rule score → teacher total (slope 0.88, intercept 9.5, R² 0.84)                         |
| ID3 decision tree grading               | `_train_models`, `decision_tree_fit`, `decision_tree_predict`, `tree_to_rules`                           | `[calibrated score, coverage, code quality]` → grade `A~F` + readable rules                                   |
| Text structure parsing                  | `parse_report`, `_match_section`, `split_sentences`                                                      | raw report → sections, sentences, coverage, missing list                                                      |

All computation is local; there is no LLM API call, no telemetry, no internet dependency.

## 6. HTTP API (selected)

| Method & path                               | Purpose                                                                 |
|---------------------------------------------|-------------------------------------------------------------------------|
| `POST /api/auth/login`                      | `{username,password}` → `{token,user}`                                  |
| `POST /api/engine/grade`                    | `{title,report,code}` → score, grade, dimensions, evidence, suggestions |
| `POST /api/engine/batch`                    | `{items:[{title,report,code}]}` → `{items, stats}`                      |
| `GET /api/engine/rubric`                    | current weights, dimension metadata, sample stats, editable flag        |
| `POST /api/engine/rubric`                   | `{weights}` → normalised weights (admin only)                           |
| `GET /api/engine/samples`                   | the 20 graded samples (`?full=1` adds report and code)                  |
| `GET /api/records?kind=report_grade`        | per-user grading history                                                |
| `GET/POST/PATCH/DELETE /api/admin/users...` | user management                                                         |
| `GET /api/admin/audit`, `/api/admin/stats`  | audit log and analytics                                                 |
| `GET /api/health`                           | liveness probe used by the single-instance launcher                     |

## 7. Rubric and grading model

| Dimension             | Key           | Default weight | Main signals                                                                  |
|-----------------------|---------------|----------------|-------------------------------------------------------------------------------|
| Correctness           | `correctness` | 30%            | purpose/result/conclusion loop, numeric data, units, parseable code           |
| Method & procedure    | `method`      | 20%            | equipment, parameters, step words, function encapsulation, comments           |
| Analysis & discussion | `analysis`    | 25%            | causal connectives, error sources, limitations, length                        |
| Academic norm         | `norm`        | 15%            | five sections, comment ratio, docstrings, line width, table/figure references |
| Academic integrity    | `integrity`   | 10%            | similarity to graded samples, data provenance, sentence repetition            |

Grade labels: A ≥ 90, B ≥ 80, C ≥ 70, D ≥ 60, F < 60. The decision tree is trained on calibrated
score, section coverage and code quality; the final grade is the **more conservative** of the tree
output and the score threshold, so a high score with missing sections or broken code cannot be graded
A. Both values and the tree rules are shown in the result panel.

## 8. Troubleshooting

- **Window does not open**: Edge/Chrome missing → falls back to the default browser; the server keeps
  running, open `http://127.0.0.1:17835/` manually.
- **Port already used**: the launcher reuses the port when the running instance is this app (single
  instance); otherwise it scans the next ports and logs the actual one.
- **Antivirus flags the PyInstaller EXE**: add an exclusion; the binary is unsigned but only bundles
  CPython, Flask and this project's code.
- **Forgot the admin password**: stop the app, delete `data/app.db` (data loss) and restart — seed
  accounts are recreated.
