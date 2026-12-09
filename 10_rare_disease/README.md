# Rare Disease Assistant — AI Introduction Final Practice (Project 10)

An offline differential-diagnosis assistant for atypical presentations. Eighteen rare diseases are encoded
with prevalence, phenotype frequencies, confirmatory tests and referral direction; the user picks phenotypes
(or types free text), and the system ranks hypotheses with a normalised Bayesian posterior, explains the
evidence, lists missing key phenotypes, and triggers clinical rules for urgent work-up.

- **Backend**: Python 3.11+ / Flask, SQLite, pure-Python algorithms (no scikit-learn, no LLM API).
- **Frontend**: Vue 3 (local `vue.global.prod.js`), SVG charts, EN/ZH switch, disease detail modal.
- **Desktop + web in one binary**: the EXE serves `0.0.0.0:17840` and opens a chromeless Edge window.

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

Open <http://127.0.0.1:17840/>.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\RareDisease.exe` (~12–18 MB, icon `App.ico`, bundled CPython + Flask + frontend).

## 4. Features

### Differential diagnosis

- 60+ phenotype vocabulary grouped into ten categories, searchable, multi-select, plus free-text matching
  through a synonym table (English and Chinese).
- Optional age and sex; age is used by the clinical rules (infant hypotonia).
- **Top 5 hypotheses** with posterior probability, prior (prevalence), cosine similarity, evidence coverage,
  matched phenotypes, missing key phenotypes (with their frequency), gene, onset, inheritance and referral.
- Probability bar chart; clicking a hypothesis opens the disease detail modal.
- Union of confirmatory tests from the top three hypotheses, each labelled with its source disease.
- Clinical rules (aortic dilation, lens dislocation, hyperammonaemia, airway swelling, anaphylaxis,
  porphyria, copper work-up, heart failure, infant hypotonia, family history) with emergency/urgent tags.
- Knowledge-graph panel: BFS paths from selected phenotypes to the leading hypothesis, plus its node/edge
  neighbourhood; "diseases sharing phenotypes" ranking.
- Explicit uncertainty sentence and a permanent "not a diagnosis" boundary strip.

### Disease library

- 18 rare diseases with prevalence, gene, onset, inheritance, specialty, phenotype frequencies (bars),
  confirmatory tests, notes and shared-phenotype diseases.

### History, settings, administration

- Analysis history with the leading hypothesis, phenotypes and triggered rules, deletion and distribution.
- Account, password change, language/theme, feedback.
- Admin: user CRUD, audit log + CSV export, analytics dashboard (shared `/api/admin/*`).

## 5. How AI is applied (course requirement mapping)

| Method               | Code location                                                               | Input → Output                                                                                                                                                                           |
|----------------------|-----------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| Bayesian inference   | `PRIORS`, `bayesian_rank()`                                                 | phenotype set → posterior over 18 diseases: `P(d)·∏P(symptom                                                                                                                             |d)` with smoothed likelihoods (30 % background rate), temperature 0.6, and a penalty for missing key phenotypes |
| Knowledge graph      | `GRAPH`, `_build_graph()`, `analyze()` / `disease_detail()` / `knowledge()` | triples `disease–has_phenotype→symptom`, `disease–suggested_test→test`, `disease–referred_to→specialty`, `disease–caused_by→gene`; BFS paths, neighbours, subgraph, node/edge statistics |
| Cosine similarity    | `_cosine_similarity()` using `core.ai_logic.cosine`                         | binary phenotype vector vs. phenotype-frequency vector → 0–1 evidence-strength score per disease                                                                                         |
| Rule-based reasoning | `RULES`, `_match_rules()`                                                   | observed phenotype set (+ age) → triggered rules with bilingual actions and urgency levels                                                                                               |

Why these are "real" algorithms: the posterior is computed from an explicit prior × likelihood model with
normalisation (not a lookup table); the knowledge graph stores 177 nodes / 224 triples and answers neighbour,
path and closure queries; cosine similarity is a genuine vector-space measure over the phenotype vocabulary;
the rule engine evaluates set-containment preconditions instead of case-by-case branching.

Deliberate safeguards: missing key phenotypes are penalised (never hidden), the uncertainty sentence is
generated from the posterior and coverage, and the disclaimer is returned by the API as well as displayed.

## 6. HTTP API

| Method & path                         | Purpose                                                                                                      |
|---------------------------------------|--------------------------------------------------------------------------------------------------------------|
| `GET /api/engine/symptoms`            | phenotype vocabulary grouped by category                                                                     |
| `GET /api/engine/diseases`            | 18 diseases with prevalence, gene, phenotype count, specialty                                                |
| `GET /api/engine/diseases/<id>`       | full detail: phenotype frequencies, tests, graph neighbours, shared diseases                                 |
| `POST /api/engine/analyze`            | `{symptoms:[ids], free_text, age, sex}` → Top 5 posterior, coverage, missing phenotypes, tests, rules, graph |
| `GET /api/engine/history`             | own analysis history + leading-hypothesis distribution                                                       |
| `GET /api/engine/knowledge`           | knowledge-graph size and relation statistics                                                                 |
| `GET /api/records?kind=rare_analysis` | raw records (shared core API)                                                                                |
| `/api/admin/*`                        | shared user / audit / stats administration                                                                   |

## 7. Project layout

```
10_rare_disease/
  app.py                entry point + META + seed accounts
  core/                 shared infrastructure (store, server, launcher, mini_ai, ai_logic)
  domain/engine.py      phenotype vocabulary, 18-disease KB, Bayesian ranking, KG, rules, routes
  web/                  index.html, app.js, style.css, base.css, ui.js, vue.global.prod.js
  dist/RareDisease.exe
```

## 8. Data note

Prevalence figures are order-of-magnitude values for teaching (e.g. Marfan ≈ 1/5,000, Fabry ≈ 1/40,000).
Phenotype frequencies are typical literature ranges rounded for readability; they are **not** a clinical
reference. Everything runs offline — no network call at runtime.

## 9. Troubleshooting

- **Window does not open**: Edge/Chrome missing → falls back to the default browser; open the URL manually.
- **Port busy**: the launcher reuses the port if it is this app, otherwise scans the next 29 ports.
- **No result**: at least one phenotype (selected or matched from free text) is required — the API returns 400.
- **Antivirus flags the EXE**: add an exclusion; the binary is unsigned but contains only CPython and this code.
