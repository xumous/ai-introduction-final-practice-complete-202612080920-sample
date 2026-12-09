# Paper Reading Assistant — AI Introduction Final Practice (Project 02)

Turn a dense paper into a map you can walk through. Paste a paper (or load the built-in
`AI-Newton` sample) and get a one-sentence summary, beginner and expert digests, evidence-linked
contributions, a method pipeline, a bilingual glossary, a clickable mind map, limitations, citable
sentences, and a question-answering box whose every answer cites numbered sentences.

Everything runs offline: no LLM API, no CDN, no telemetry. The only Python dependency is Flask; all
algorithms are implemented with the standard library plus the shared `core/` modules.

## 1. Demo accounts

| Role  | Username  | Password       |
|-------|-----------|----------------|
| Admin | `admin`   | `Admin@2026`   |
| User  | `student` | `Student@2026` |

Registration is open on the sign-in screen (new accounts get the `user` role). Administrators can
create, disable, reset and delete accounts; the last active administrator is protected.

## 2. Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + HTTP server on 0.0.0.0:17832
.\.venv\Scripts\python app.py --web    # web server only
```

Open <http://127.0.0.1:17832/>. Closing the desktop window does not stop the backend.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\PaperReader.exe` (single file, `App.ico` embedded, CPython + Flask + frontend inside).
Runtime data lives next to the EXE in `data/` (`app.db`, `logs/`, `browser_profile/`); if that folder
is read-only the app falls back to `%LOCALAPPDATA%\AI101FinalPractice\ai101_02_paper_reader\`.

## 4. Features

### Student workspace

- **Paper input**: paste up to 80 000 characters, optionally give a title, or load the built-in
  1 500-word sample paper (*AI-Newton: A Concept-Driven Physical Law Discovery System without Prior
  Physical Knowledge*, original text written for this project).
- **Summary tab**: one-sentence takeaway, beginner digest (problem → what they built → what they
  found), expert digest (setting → method → evidence → takeaway), 3–5 contributions with the exact
  supporting sentence, method pipeline steps, sentence-role bar chart, limitations grouped by type,
  future work, and citable “golden” sentences.
- **Mind map tab**: an SVG tree (root → section branches → term/sentence leaves). Every node is
  clickable and shows the linked sentence; sentence numbers are printed on the canvas.
- **Glossary tab**: top TF-IDF terms with bilingual definitions, TF-IDF weight bar, number of
  sentences and first-appearance section; the raw top-24 weighted term list is shown as chips.
- **Ask-the-paper tab**: hybrid BM25 + LSA retrieval over sentences; answers are quoted from
  numbered sentences with per-sentence BM25 / LSA score bars. When nothing matches, the assistant
  answers “The paper does not mention this.”
- Markdown export of the whole report, copy buttons for citations, English default with one-click 中文,
  dark/light theme, password change, feedback.

### Administrator console

- User CRUD, role selection, account disable, password reset, last-admin protection.
- Audit log (login/logout, analyses, questions, admin actions) with CSV export.
- Analytics: user counts, record counts, audit totals, action distribution chart, uptime.

## 5. AI methods (course requirement mapping)

| Method                                    | Code location                                                                | Input → Output                                                                                                         |
|-------------------------------------------|------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------|
| Sentence segmentation & section detection | `domain/engine.py` → `parse_paper()`                                         | Raw paper text → list of `{id, section, text, tokens}`                                                                 |
| TF-IDF weighting                          | `tfidf_table()` (uses `core.ai_logic.tfidf_fit`)                             | Sentences → term weights, keyword ranking, per-sentence information mass                                               |
| LSA (PCA/SVD) semantic space              | `build_lsa()`, `project_query()` (uses `core.mini_ai.pca_fit`)               | Top-90 TF-IDF terms × sentences → 3-D semantic vectors + explained variance                                            |
| TextRank extractive ranking               | `textrank_scores()`                                                          | Sentence similarity graph → PageRank score per sentence (0–1)                                                          |
| BM25 retrieval                            | `bm25_scores()` (k1=1.5, b=0.75, light stemming)                             | Query tokens + sentence tokens → BM25 score per sentence                                                               |
| Hybrid retrieval                          | `answer_question()`                                                          | Question → `0.6·BM25 + 0.4·LSA` ranking, top-3 citations, found / not-found decision                                   |
| Naive Bayes sentence roles                | `ROLE_MODEL`, `classify_role()` (uses `core.mini_ai.naive_bayes_*`)          | Sentence tokens → role (background / objective / method / experiment / result / limitation / conclusion) + probability |
| Rule-based cue detection                  | `ROLE_CUES`, `QUERY_BRIDGE`                                                  | Sentence text → cue hits used as NB score bonus; Chinese question → English query terms                                |
| Template NLG (bilingual)                  | `make_summaries()`, `make_contributions()`, `make_limits()`, `make_quotes()` | Structured features → EN/ZH prose, every claim tied to a sentence id                                                   |

Why this is not a “fake” pipeline: the summaries are extractive (quotes), the keywords come from a
real TF-IDF computation, the retrieval scores are printed in the UI, and the sentence-role classifier
is a trained multinomial Naive Bayes model with a documented training corpus.

## 6. HTTP API

| Method & path                                                      | Body / query                       | Purpose                                                 |
|--------------------------------------------------------------------|------------------------------------|---------------------------------------------------------|
| `GET /api/engine/paper/sample`                                     | –                                  | built-in sample paper + word/sentence counts            |
| `POST /api/engine/analyze`                                         | `{text, title?}`                   | full reading report (`*_en` / `*_zh` fields) + `digest` |
| `POST /api/engine/ask`                                             | `{question, digest?, text?, lang}` | answer + citations + BM25/LSA scores                    |
| `GET /api/engine/history`                                          | –                                  | current user's saved analyses                           |
| `POST /api/auth/login`, `/register`, `/logout`, `/password`        | –                                  | shared authentication                                   |
| `GET/POST/PATCH/DELETE /api/admin/users...`                        | –                                  | administrator user management                           |
| `GET /api/admin/audit`, `/api/admin/audit.csv`, `/api/admin/stats` | –                                  | audit and analytics                                     |
| `GET /api/health`, `/api/meta`                                     | –                                  | liveness probe and metadata                             |

All business responses use `{"ok": true, "data": ...}`; errors return `{"ok": false, "error": "..."}`
with a 4xx status.

## 7. Project layout

```
02_paper_reader/
  app.py                  entry point, META (name/slogan/port/methods), seed accounts
  core/                   shared infrastructure (store, Flask factory, launcher, mini_ai, ai_logic)
  domain/engine.py        parsing, TF-IDF, LSA, TextRank, BM25, NB role classifier, routes
  web/app.js              Vue 3 single-page app (auth, workbench, mind map, glossary, Q&A, admin)
  web/style.css           project styles (hero, tabs, mind map, quote cards, responsive)
  web/index.html          SPA shell
  build.ps1 / App.ico     packaging
  README.md / README.zh-CN.md
```

## 8. Troubleshooting

- **“Please paste at least 200 characters”** — the analyzer needs real text; load the sample first.
- **Answer says the paper does not mention it** — BM25 and LSA both scored below threshold. Try the
  terminology used in the paper (e.g. “description length”, “inverse-square law”).
- **Long papers feel slow** — the LSA step builds a 90-dimensional TF-IDF matrix and runs PCA; a
  1 500-word paper takes about one second on a laptop CPU. Papers above ~20 000 words still work but
  take longer.
- **Window does not open** — Edge/Chrome missing; open `http://127.0.0.1:17832/` manually.
- **Port already used** — the launcher reuses the port if this app owns it, otherwise scans the next
  29 ports; the actual port is logged in `data/logs/app.log`.
- **Forgot the admin password** — stop the app, delete `data/app.db` (data loss) and restart; the
  seed accounts are recreated.

## 9. Academic integrity note

Every generated statement is either a quotation of the analysed paper or a statement about the
analysis itself (e.g. “sentence 23 has the highest TextRank score”). The assistant never invents
paper content: when retrieval fails it says so explicitly.
