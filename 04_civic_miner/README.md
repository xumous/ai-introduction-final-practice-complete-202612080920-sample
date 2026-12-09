# Civic Value Miner — AI Introduction Final Practice (Project 04)

Mine history for the people and moments that inspire. Paste a text about the history of computing in
China (or load the built-in 1 150-character document) and the tool extracts people, institutions,
events, years and achievements, links them into relations and a timeline, clusters the topics, maps
them onto civic values, and drafts a 45-minute course case with cited evidence.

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
.\.venv\Scripts\python app.py          # desktop window + HTTP server on 0.0.0.0:17834
.\.venv\Scripts\python app.py --web    # web server only
```

Open <http://127.0.0.1:17834/>. Closing the desktop window does not stop the backend.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\CivicMiner.exe`. Runtime data lives next to the EXE in `data/`, or in
`%LOCALAPPDATA%\AI101FinalPractice\ai101_04_civic_miner\` when that folder is read-only.

## 4. Features

### Mining workspace

- **Document input**: title + body (up to 60 000 characters), or the built-in sample
  “中国计算机发展史（1956—2020）” covering Hua Luogeng, Ci Yungui / Yinhe, Wang Xuan / laser
  phototypesetting, Li Guojie / Dawning, Hu Weiwu / Loongson, Kylin, Tianhe and Sunway TaihuLight.
- **Entities tab**: five entity types (person / institution / event / year / achievement) with counts,
  first sentence and evidence; the document is rendered with colour-coded, clickable highlights;
  a filter by type; an entity-count bar chart; keyword chips (TF-IDF, domain terms highlighted);
  and a relation table for person–achievement, event–year and institution–person triples.
- **Timeline tab**: year-by-year vertical timeline; each entry shows the full sentence plus the people,
  achievements and events it mentions.
- **Topics tab**: sentence-level TF-IDF → K-Means (k = 4) with a PCA scatter (points coloured by
  cluster), explained variance, inertia, per-cluster top terms and member sentence ids, plus the
  TextRank-top sentences.
- **Teaching case tab**: duration selector (30 / 45 / 60 min), one-click generation of a full case
  (objectives, opening, people stories, technical knowledge points, value mapping, discussion
  questions, homework, blackboard design, time plan, key sentences) and Markdown export in Chinese
  or English.
- **Case archive**: every generated case is stored per account, can be reopened in a preview modal
  and downloaded again.

### Administrator console

- User management (create, disable, reset, delete, last-admin protection).
- Audit log (login, analyses, case generation, admin actions) with CSV export.
- Analytics dashboard with user/record/audit counters and an action distribution chart.

## 5. AI methods (course requirement mapping)

| Method                              | Code location                                                        | Input → Output                                                                                                                  |
|-------------------------------------|----------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------|
| Rule-based NER (dictionary + regex) | `domain/engine.py` → `detect_entities()`                             | Document text → entity records (type, name, EN/ZH description, mention count, sentence ids, evidence) + highlight spans         |
| Regex extraction                    | `YEAR_RE`, `ORG_SUFFIX_RE`                                           | Text → years (19xx/20xx) and institutions ending in 研究所/大学/公司/…                                                                 |
| Relation extraction                 | `extract_relations()`                                                | Entity table + sentences → `(person, worked on, achievement)`, `(event, happened in, year)`, `(institution, member of, person)` |
| Timeline construction               | `build_timeline()`                                                   | Year entities + sentences → ordered year nodes with entities                                                                    |
| TF-IDF weighting                    | `keyword_table()`, `build_topics()` (uses `core.ai_logic.tfidf_fit`) | Sentences → term weights / keyword ranking                                                                                      |
| K-Means clustering                  | `build_topics()` (uses `core.mini_ai.kmeans_fit`)                    | 60-dim TF-IDF matrix → 4 clusters, assignment, inertia                                                                          |
| PCA projection                      | `build_topics()` (uses `core.mini_ai.pca_fit`)                       | 60-dim vectors → 2-D scatter + explained variance                                                                               |
| TextRank ranking                    | `rank_sentences()`                                                   | Sentence similarity graph → PageRank score, blended with entity density                                                         |
| Value mapping (rule engine)         | `VALUE_RULES`, `value_mapping()`                                     | Sentences + keywords → value points with evidence sentences                                                                     |
| Template NLG (bilingual)            | `build_case()`, `case_markdown()`                                    | Entities/timeline/clusters/values → 45-minute case in EN and ZH                                                                 |

Why the results are auditable: every entity shows its sentence ids and evidence sentence, every
relation stores `sentence`, the cluster cards list member sentence ids, and every case paragraph
carries `S<n>` citations that point back to the source text.

## 6. HTTP API

| Method & path                                                                       | Body / query                          | Purpose                                                                    |
|-------------------------------------------------------------------------------------|---------------------------------------|----------------------------------------------------------------------------|
| `GET /api/engine/document/sample`                                                   | –                                     | built-in history document + character/sentence counts                      |
| `POST /api/engine/analyze`                                                          | `{text, title?}`                      | entities, highlights, relations, timeline, topics, keywords, values, stats |
| `POST /api/engine/case`                                                             | `{digest? , text?, title?, duration}` | 45-minute case structure + `md_en` / `md_zh`                               |
| `GET /api/engine/cases`                                                             | –                                     | saved cases of the current user                                            |
| `GET /api/records?kind=civic_case`, `DELETE /api/records/<id>`                      | –                                     | archive management                                                         |
| `POST /api/auth/login`, `/register`, `/logout`, `/password`                         | –                                     | shared authentication                                                      |
| `GET/POST/PATCH/DELETE /api/admin/users...`, `/api/admin/audit`, `/api/admin/stats` | –                                     | administration                                                             |
| `GET /api/health`, `/api/meta`                                                      | –                                     | liveness probe and metadata                                                |

All business responses use `{"ok": true, "data": ...}`; errors return `{"ok": false, "error": "..."}`
with a 4xx status.

## 7. Project layout

```
04_civic_miner/
  app.py                  entry point, META (name/slogan/port/methods), seed accounts
  core/                   shared infrastructure (store, Flask factory, launcher, mini_ai, ai_logic)
  domain/engine.py        entity dictionaries, NER, relations, timeline, clustering, NLG, routes
  web/app.js              Vue 3 SPA (mining tabs, highlights, timeline, scatter, case, admin)
  web/style.css           project styles (highlights, timeline, case layout, responsive)
  web/index.html          SPA shell
  build.ps1 / App.ico     packaging
  README.md / README.zh-CN.md
```

## 8. Troubleshooting

- **“Please paste at least 100 characters”** — analysis needs real text; load the sample first.
- **Few entities on a custom document** — the NER is dictionary + suffix/regex based. Add names to
  `PERSONS` / `ORGS` / `EVENTS` / `ACHIEVEMENTS` in `domain/engine.py` to recognise more; years and
  institutions with standard suffixes are always detected.
- **Scatter looks empty** — clustering needs at least three sentences.
- **Case text repeats a phrase** — the case is assembled from extracted evidence; every paragraph is a
  real quotation, so overlapping evidence is expected.
- **Window does not open** — Edge/Chrome missing; open `http://127.0.0.1:17834/` manually.
- **Port already used** — the launcher reuses the port when this app owns it, otherwise scans the next
  29 ports; the actual port is written to `data/logs/app.log`.
- **Forgot the admin password** — stop the app, delete `data/app.db` (data loss) and restart.

## 9. Design notes

- The dictionaries are deliberately small and readable so the extraction is explainable in class;
  regex handles the open-ended categories (years, institution suffixes).
- Value mapping is a transparent keyword rule base (`VALUE_RULES`) instead of a classifier: teachers
  can see exactly which words triggered "independent innovation" or "serving the nation".
- The generated case is a teaching draft, not an authoritative text; every claim includes a sentence
  number so it can be checked against the source before classroom use.
