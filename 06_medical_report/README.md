# Medical Report Interpreter — AI Introduction Final Practice (Project 06)

An offline assistant that reads a pasted blood routine, liver or metabolic report, recognises the
indicators, flags values outside the reference range, explains each one in plain language, and keeps
hard safety boundaries: no invented values, a permanent disclaimer, emergency thresholds and
red-flag symptoms.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), pure-Python algorithms (no scikit-learn, no LLM, no network).
- **Frontend**: Vue 3 (local `vue.global.prod.js`), hand-written SVG charts, bilingual EN/ZH.
- **Desktop + Web in one binary**: the EXE serves `0.0.0.0:17836` and opens a chromeless Edge/Chrome
  app window; closing the window does not stop the backend.

## 1. Demo accounts

| Role  | Username  | Password       |
|-------|-----------|----------------|
| Admin | `admin`   | `Admin@2026`   |
| User  | `student` | `Student@2026` |

Registration is open on the sign-in screen; new accounts get the `user` role.

## 2. Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only
```

Open <http://127.0.0.1:17836/>.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\MedicalReport.exe` (single file, icon embedded, no Python/Node on the target machine).
Runtime data (`data/app.db`, `data/logs/app.log`, `data/browser_profile/`) is created next to the EXE.

## 4. Features

### Interpret a report

- Paste free-form text (English or Chinese) or load one of three built-in examples: blood routine with
  an infection pattern, liver panel after fatty-liver follow-up, and a metabolic/lipid panel.
- The recogniser extracts indicator name, numeric value, unit and reference range (from the line when
  written, otherwise the dictionary default) and classifies each value as **above / within / below**.
- Parsed table with the source line number for every value, so the user can verify the extraction.
- Per-indicator explanation cards: what the indicator is, what *this* value means, and what to do.
- Overall lifestyle suggestions grouped by affected system (glycemic, lipid, liver, blood count,
  kidney/uric acid, thyroid).
- **Metabolic risk**: logistic regression trained on 400 synthetic samples (fixed seed), shown as a
  probability ring plus per-feature contributions and training accuracy.
- **Risk level**: ID3 decision tree on abnormal count, glucose, HbA1c and triglycerides; the readable
  IF/THEN rules are displayed.
- Lines containing numbers that could not be attributed to a known indicator are listed, not guessed.

### Safety boundaries (the core of this project)

- A permanent disclaimer on every result and a confirmation dialog on the first interpretation.
- If no known indicator is found, the assistant **refuses** and explains how to paste the report
  (the "refused" state is a first-class UI state, not an error toast).
- Emergency thresholds (e.g. glucose < 3.0 or > 13.9 mmol/L, WBC > 30 ×10^9/L, platelets < 30 ×10^9/L,
  haemoglobin < 60 g/L, ALT > 300 U/L, bilirubin > 100 µmol/L, creatinine > 500 µmol/L) trigger a red
  "seek care now" banner.
- Red-flag symptom keywords in the text (chest pain, fainting, vomiting blood, 胸痛, 晕厥 …) trigger the
  same banner.
- Values that were not present are never invented: missing model features are imputed with population
  medians and visibly marked "imputed".

### History and trends

- Save a report to the account; the history page lists saved summaries and draws a trend line per
  indicator (last 12 points) with the reference range shown.

### Bilingual UI and admin console

English by default, one-click 中文 in the top-right corner (also in the sidebar and settings page).
Dark/light theme, password change, feedback. Administrators get user management, audit log with CSV
export, and an analytics dashboard.

## 5. How AI is applied (course requirement mapping)

| Method                             | Code location                                                                                            | Input → Output                                                                         |
|------------------------------------|----------------------------------------------------------------------------------------------------------|----------------------------------------------------------------------------------------|
| Medical NER (dictionary + regex)   | `domain/engine.py::parse_report`, `_match_indicator`, `_line_value`, `_detect_range`, `_status`          | raw text → `[{key, name, value, unit, low, high, status, source_line}]`                |
| Synthetic-data logistic regression | `_synthetic_dataset`, `_scale_row`, `_train_models`, `logistic_regression_fit`, `logistic_predict_proba` | 400 synthetic rows × 6 features → metabolic-risk probability 0–1, training accuracy    |
| ID3 decision tree                  | `_train_models`, `decision_tree_fit`, `decision_tree_predict`, `tree_to_rules`, `_risk_assessment`       | `[abnormal_count, glucose, HbA1c, TG]` → risk level `low/medium/high` + readable rules |
| Rule-based safety guard            | `_safety`, `CRITICAL`, `RED_FLAG_WORDS`, `interpret` (refusal branch)                                    | parsed items + text → `{critical[], symptoms[], urgent, action_en/zh}` or a refusal    |
| Explanation generation             | `_explain_item`, `_panel_summary`, `_overall_advice`                                                     | indicators + dictionary → bilingual cards and 3–6 tailored suggestions                 |

Everything runs locally: no LLM API call, no telemetry, no internet dependency.

## 6. HTTP API (selected)

| Method & path                               | Purpose                                                           |
|---------------------------------------------|-------------------------------------------------------------------|
| `POST /api/auth/login`                      | `{username,password}` → `{token,user}`                            |
| `POST /api/engine/interpret`                | `{text}` → items, risk, explanations, advice, safety, disclaimer  |
| `GET /api/engine/catalog`                   | 20 indicators, 3 examples, model card (accuracy/samples/features) |
| `GET /api/engine/history`                   | saved report summaries + per-indicator trend series               |
| `POST /api/engine/report`                   | `{text}` → re-interpret and save a value snapshot for trends      |
| `GET /api/records?kind=medical_report`      | generic record listing                                            |
| `GET/POST/PATCH/DELETE /api/admin/users...` | user management                                                   |
| `GET /api/admin/audit`, `/api/admin/stats`  | audit log and analytics                                           |
| `GET /api/health`                           | liveness probe used by the single-instance launcher               |

## 7. Recognised indicators (20)

Blood routine: WBC, RBC, haemoglobin, platelets, neutrophil %, lymphocyte %.
Liver: ALT, AST, GGT, total bilirubin, albumin.
Glycemic: fasting glucose, HbA1c.
Lipids: total cholesterol, triglycerides, HDL, LDL.
Kidney: creatinine, uric acid. Thyroid: TSH.

Reference ranges follow common adult laboratory intervals and are only used when the pasted line does
not provide its own range.

## 8. Troubleshooting

- **Window does not open**: Edge/Chrome missing → falls back to the default browser; the server keeps
  running, open `http://127.0.0.1:17836/` manually.
- **Port already used**: the launcher reuses the port when the running instance is this app (single
  instance); otherwise it scans the next ports and logs the actual one.
- **An indicator is not recognised**: paste it as `NAME value unit reference low-high`; aliases are
  listed on the dictionary page, and unmatched numeric lines are shown explicitly.
- **Antivirus flags the PyInstaller EXE**: add an exclusion; the binary is unsigned but only bundles
  CPython, Flask and this project's code.
