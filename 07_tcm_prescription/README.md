# TCM Prescription Checker — AI Introduction Final Practice (Project 07)

An offline workbench that turns selected symptoms into ranked classical formulas, then **proves**
whether the combination is safe: every pair of herbs is checked against the eighteen incompatibilities
(十八反) and nineteen mutual restraints (十九畏) with a Prolog-style Horn-clause backward-chaining engine.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), pure-Python algorithms (no scikit-learn, no LLM, no network).
- **Frontend**: Vue 3 (local `vue.global.prod.js`), hand-drawn layered SVG knowledge graph, bilingual EN/ZH.
- **Desktop + Web in one binary**: the EXE serves `0.0.0.0:17837` and opens a chromeless Edge/Chrome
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

Open <http://127.0.0.1:17837/>.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\TcmPrescription.exe` (single file, icon embedded, no Python/Node on the target machine).
Runtime data (`data/app.db`, `data/logs/app.log`, `data/browser_profile/`) is created next to the EXE.

## 4. Features

### Formula recommendation

- 30 symptoms as chips plus a free-text box (Chinese or English aliases are matched).
- Ranking = `0.7 × TF-IDF cosine similarity + 0.3 × symptom coverage` over 18 classical formulas.
- Top-3 cards show score, coverage, matched symptoms, effect, indications, composition with doses,
  usual dose ranges, decoction method, classical modifications and cautions.
- A knowledge graph (symptoms → formula → herbs → conflict edges) is rendered as layered SVG with a
  formula selector; conflict edges are red dashed.
- Full formula detail modal and herb detail modal (nature, flavour, meridians, dose, actions, cautions).

### Compatibility check (the core of this project)

- Select herbs (74 in total, searchable) and optionally enter a dose for each.
- Every one of the 23 classical pair rules is evaluated and displayed as **hit / miss**, including rows
  where one herb is absent (explained as "one or both herbs are absent").
- Each hit is produced by `backward_chain` from `core.ai_logic`: facts `herb_pair(a,b,type)` plus rules
  `conflict(?a,?b,?t) :- herb_pair(?a,?b,?t)` and the symmetry rule `conflict(?a,?b,?t) :- conflict(?b,?a,?t)`.
- Dose warnings (dose > 1.5 × usual maximum), pregnancy/special cautions, unknown herb names and a
  risk summary are returned together with the engine statistics (facts / rules count).
- The same check runs automatically for every recommended formula, shown as a green "passed" or red
  "incompatible" badge.

### Knowledge base, history, bilingual UI

- Formulas tab (18 cards with symptoms and effects) and Herbs tab (74 herbs, searchable, click for detail).
- Recommendation history per account with delete.
- English by default, one-click 中文 in the top-right corner (also in the sidebar and settings page).
- Dark/light theme, password change, feedback.
- Administrator console: user management, audit log with CSV export, analytics dashboard.

## 5. How AI is applied (course requirement mapping)

| Method                           | Code location                                                                                                     | Input → Output                                                                              |
|----------------------------------|-------------------------------------------------------------------------------------------------------------------|---------------------------------------------------------------------------------------------|
| Knowledge graph                  | `domain/engine.py::KG` (built with `core.ai_logic.KnowledgeGraph`), `_kg_payload`                                 | symptom/formula/herb/conflict triples → layered `{nodes[], edges[], width, height}` for SVG |
| First-order logic / Horn clauses | `CONFLICT_LIST`, `PAIR_FACTS`, `LOGIC_RULES`, `_prove_conflict`, `_conflict_table` (`backward_chain`)             | herb pair → `{hit, type, proof}`; full table of 23 rules with hit/miss                      |
| TF-IDF + cosine similarity       | `_formula_document`, `FORMULA_CORPUS`, `TFIDF`, `_recommend`                                                      | symptom ids + free text → ranked formulas `[{score, similarity, coverage, matched}]`        |
| Production rules                 | `_conflict_table` dose check, `compatibility` (dose / pregnancy / risk aggregation), `_recommend` (dose_warnings) | herb + dose → warnings, risk notes                                                          |
| Bilingual generation             | `_reasons`, `_explain`-style dictionaries, `*_en` / `*_zh` fields                                                 | structured result → bilingual cards                                                         |

Everything runs locally: no LLM API call, no telemetry, no internet dependency.

## 6. HTTP API (selected)

| Method & path                               | Purpose                                                                                        |
|---------------------------------------------|------------------------------------------------------------------------------------------------|
| `POST /api/auth/login`                      | `{username,password}` → `{token,user}`                                                         |
| `POST /api/engine/recommend`                | `{symptoms:[ids], text}` → top-3 formulas + compatibility + reasons                            |
| `POST /api/engine/compatibility`            | `{herbs:[{name,dose}]}` → 23 rule checks, conflicts, dose/pregnancy warnings                   |
| `GET /api/engine/formulas`                  | 18 formulas (composition, effects, indications, decoction, modifications) + symptom dictionary |
| `GET /api/engine/herbs`                     | 74 herbs with nature, flavour, meridians, dose range, actions, cautions                        |
| `GET /api/engine/kg?formula=<key>`          | layered sub-graph for one formula + graph statistics                                           |
| `GET /api/records?kind=tcm_recommend`       | recommendation history                                                                         |
| `GET/POST/PATCH/DELETE /api/admin/users...` | user management                                                                                |
| `GET /api/admin/audit`, `/api/admin/stats`  | audit log and analytics                                                                        |
| `GET /api/health`                           | liveness probe used by the single-instance launcher                                            |

## 7. Knowledge base size

- 30 symptoms (exterior, lung, spleen, stomach, heart, liver, kidney, fluid, blood …).
- 18 classical formulas from《伤寒论》《温病条辨》《太平惠民和剂局方》《脾胃论》《医林改错》 etc.
- 74 herbs, including the herbs that only appear in the compatibility rules.
- 23 conflict rules: 14 from the eighteen incompatibilities, 9 from the nineteen mutual restraints.

## 8. Safety statement

Classical texts are references, not an individual prescription. The app always shows a disclaimer and
never claims to replace a licensed TCM physician. Pregnancy and toxic-herb cautions are surfaced for
every selected herb, and dose warnings fire when a dose exceeds 1.5 × the usual maximum.

## 9. Troubleshooting

- **Window does not open**: Edge/Chrome missing → falls back to the default browser; the server keeps
  running, open `http://127.0.0.1:17837/` manually.
- **Port already used**: the launcher reuses the port when the running instance is this app (single
  instance); otherwise it scans the next ports and logs the actual one.
- **A herb name is not recognised**: use the Chinese name, the pinyin key (e.g. `gancao`) or the English
  name; the compatibility page lists all 74 names and reports unrecognised input explicitly.
- **Antivirus flags the PyInstaller EXE**: add an exclusion; the binary is unsigned but only bundles
  CPython, Flask and this project's code.
