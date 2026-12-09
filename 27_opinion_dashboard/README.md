# Opinion Radar — AI Introduction Final Practice (Project 27)

An offline monitoring dashboard for the question every dean is asking: **what does campus really
think about AI entering the university classroom?** It ships with 60 bilingual posts and runs
sentiment analysis, emotion classification, topic clustering, PCA projection, PageRank influence
ranking and automatic bilingual briefings — all locally.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), pure-Python NLP/ML (no scikit-learn, no network).
- **Frontend**: Vue 3 (local `vue.global.prod.js`), hand-written SVG charts, bilingual EN/ZH.
- **Desktop + Web in one binary**: the packaged EXE starts the HTTP server on `0.0.0.0:17857` and opens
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
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only
```

Open <http://127.0.0.1:17857/> locally, or `http://<LAN-IP>:17857/` from another device.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\OpinionDashboard.exe`. Runtime data (`data/app.db`, `data/logs/app.log`) is created next
to the EXE, or under `%LOCALAPPDATA%\AI101FinalPractice\ai101_27_opinion_dashboard\` when the folder
is read-only.

## 4. Features

### Dashboard

- **Filters**: keyword, sentiment (positive / neutral / negative), emotion, account, topic cluster,
  number of clusters (3–5) and the negative-share alert threshold.
- **Alert bars**: red when the negative share passes the threshold, amber when concern dominates,
  green when everything is calm.
- **KPI cards**: posts analysed, negative share, engagement, active accounts, average sentiment,
  number of topics.
- **Hourly trend**: volume as an SVG line chart plus negative share as bars.
- **Sentiment mix**: dictionary scoring with negation/intensifier handling and an education-specific
  lexicon; a donut shows the negative share.
- **Emotion labels**: Naive Bayes classifies tone (support / concern / criticism / expectation /
  neutral), kept consistent with polarity.
- **Topic clusters**: TF-IDF → LSA → K-Means; each cluster shows its size, top terms and negative
  share; clicking a cluster filters the whole dashboard.
- **Semantic map**: PCA projection of every post onto two components, coloured by cluster.
- **Post stream**: author, role, timestamp, sentiment, emotion, likes, reposts and cluster.
- **Export**: the filtered stream can be downloaded as CSV (UTF-8 with BOM, Excel-friendly).
- **Influencers**: weighted PageRank over the repost graph; click an account to filter.

### Briefing

- One click produces a **headline plus four sections** (situation, trend, risk, recommended actions)
  in English and Chinese, using the filters currently active on the dashboard.
- Copy to clipboard or download as Markdown; every generation is saved to history.

### Import, history and administration

- Paste a JSON array of posts (author, content_en/content_zh, likes, reposts, created_at); rows are
  validated, stored per account and merged into every analysis; imported posts can be cleared.
- History of analyses and briefings per account, with delete.
- Password change, language (EN default / 中文), dark-light theme, feedback.
- Admin: user CRUD, audit log with CSV export, analytics dashboard.

## 5. How AI is applied (course requirement mapping)

| Method                       | Code location                                                 | Input → Output                                       |
|------------------------------|---------------------------------------------------------------|------------------------------------------------------|
| Lexicon sentiment + negation | `analyze_sentiment` (wraps `core.ai_logic.sentiment_analyze`) | post text → score in [-1,1], label, hit words        |
| Domain lexicon fusion        | `DOMAIN_POSITIVE` / `DOMAIN_NEGATIVE`                         | tokens → domain polarity                             |
| Naive Bayes emotion          | `EMOTION_MODEL`, `classify_emotion`                           | tokens → emotion label + top-3 probabilities         |
| TF-IDF                       | `core.ai_logic.tfidf_fit` (`cluster_posts`)                   | documents → L2-normalised vectors                    |
| K-Means                      | `core.mini_ai.kmeans_fit`                                     | vectors → cluster labels, centroids, inertia         |
| PCA (LSA)                    | `core.mini_ai.pca_fit`                                        | 140-dim vectors → 5-dim semantic space + 2-D scatter |
| PageRank                     | `pagerank` / `build_edges`                                    | repost graph → influence score per account           |
| Briefing generation          | `make_brief`                                                  | statistics → four-section bilingual text             |

Everything runs locally: no LLM call, no telemetry, no internet dependency.

## 6. Project layout

```
27_opinion_dashboard/
  app.py                  entry point + metadata + seed accounts
  core/                   shared infrastructure (store, server, launcher, mini_ai, ai_logic)
  domain/engine.py        60 posts, sentiment, NB emotion, K-Means, PCA, PageRank, briefing, routes
  web/                    index.html, app.js, style.css, base.css, ui.js, vue.global.prod.js
  build.ps1               PyInstaller one-file build
  README.md / README.zh-CN.md
```

## 7. HTTP API

| Method & path                               | Purpose                                                                       |
|---------------------------------------------|-------------------------------------------------------------------------------|
| `GET /api/engine/dashboard`                 | default full analysis for the first screen                                    |
| `POST /api/engine/analyze`                  | `{keyword,sentiment,emotion,author,cluster,k,threshold,lang}` → full analysis |
| `POST /api/engine/import`                   | `{posts:"[{...}]"}` → imported + re-analysed dataset                          |
| `POST /api/engine/import/clear`             | remove all imported posts of this account                                     |
| `POST /api/engine/brief`                    | same filter body → bilingual four-section briefing                            |
| `GET /api/engine/history`                   | analyses / briefings / imports of the current user                            |
| `GET /api/engine/authors`                   | account directory with live PageRank scores                                   |
| `POST /api/auth/login`                      | `{username,password}` → `{token,user}`                                        |
| `GET/POST/PATCH/DELETE /api/admin/users...` | administrator user management                                                 |
| `GET /api/admin/audit`, `/api/admin/stats`  | audit log and analytics                                                       |
| `GET /api/health`                           | liveness probe used by the single-instance launcher                           |

Example:

```powershell
$body = '{"k":4,"threshold":0.3,"sentiment":"negative","lang":"en"}'
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:17857/api/engine/analyze -ContentType application/json -Body $body
```

## 8. Troubleshooting

- **Window does not open**: Edge/Chrome missing → the app falls back to the default browser.
  The server keeps running; open `http://127.0.0.1:17857/` manually.
- **Port already used**: the launcher reuses the port if it is this app (single instance), otherwise
  scans the next 29 ports. The actual port is written to `data/logs/app.log`.
- **A cluster looks like “Mixed discussion”**: unsupervised topic naming only uses keyword overlap;
  it is a hint, not a ground truth. Look at the top terms next to the label.
- **Import rejected**: each row needs `content_en` or `content_zh` (≤400 chars), maximum 40 rows.
- **Antivirus flags a PyInstaller EXE**: add an exclusion; the binary contains only the bundled
  Python runtime and this project's code.

## 9. Academic integrity note

The 60 posts are synthetic but written to resemble real campus debate, and the timestamps are fixed
so every demo is reproducible. Sentiment, clustering, PCA, PageRank and Naive Bayes are real
implementations computed at request time; nothing on screen is a pre-recorded animation.
