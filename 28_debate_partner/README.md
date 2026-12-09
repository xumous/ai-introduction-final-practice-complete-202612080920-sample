# AI Debate Partner — AI Introduction Final Practice (Project 28)

An offline debate teammate: it **builds your case** as an argument graph, then lets a **minimax
opponent attack it**, scores your rebuttals and flags logical fallacies.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), pure-Python search/NLP (no LLM API, no network).
- **Frontend**: Vue 3 (local `vue.global.prod.js`), hand-written SVG (argument graph, donut, bars), bilingual EN/ZH.
- **Desktop + Web in one binary**: the packaged EXE starts the HTTP server on `0.0.0.0:17858` and opens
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

Open <http://127.0.0.1:17858/> locally, or `http://<LAN-IP>:17858/` from another device.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\DebatePartner.exe`. Runtime data (`data/app.db`, `data/logs/app.log`) is created next to
the EXE, or under `%LOCALAPPDATA%\AI101FinalPractice\ai101_28_debate_partner\` when the folder is
read-only.

## 4. Features

### Build the case

- Motion in English and Chinese (default: *AI does more good than harm* / 人工智能利大于弊还是弊大于利),
  and a side (pro / con).
- The partner selects three arguments from a **24-card library** across technology, employment,
  ethics, education and safety, using TF-IDF relevance and a domain-diversity bonus.
- Every reason ships with evidence, a prepared rebuttal, the opponent's best hit, evidence strength
  and vulnerability.
- **Argument graph**: claim at the top, reasons in the middle, evidence and rebuttals at the bottom;
  dashed edges are defences. Click any node to read it in full.
- **Strength score**: logic, evidence, coverage, rebuttal and fallacy risk, with a donut and bars.
- **Speaking outline**: claim → reasons → evidence → rebuttals, copyable in one click; JSON export.

### Opponent attack

- Minimax with **alpha-beta pruning** over the argument graph: the opponent minimises your case
  value, you maximise it with defences (search depth 6 plies = 3 attacks + 3 defences).
- Returns the **three worst attacks**, each with damage, target reason and the recommended defence,
  plus the worst-case case value after the exchange.

### Mock debate

- Multi-round attack/defence script generated from the search result (1–5 rounds).
- Type your own rebuttal: it is scored on logic, evidence, relevance and rebuttal, and the AI coach
  replies with what works and what to improve.
- **Fallacy detection** with eight rules (slippery slope, ad hominem, hasty generalisation, appeal to
  authority, false dilemma, circular reasoning, whataboutism, straw man), each showing the matched
  snippet and a bilingual explanation.

### Library, history and administration

- Filterable 24-card library showing evidence, the opponent's hit and the standard defence.
- History of cases, attacks, debates and scores per account, with delete.
- Password change, language (EN default / 中文), dark-light theme, feedback.
- Admin: user CRUD, audit log with CSV export, analytics dashboard.

## 5. How AI is applied (course requirement mapping)

| Method                                    | Code location                                                         | Input → Output                                                          |
|-------------------------------------------|-----------------------------------------------------------------------|-------------------------------------------------------------------------|
| Argument graph (knowledge representation) | `build_case`                                                          | topic + stance → nodes (claim/reason/evidence/rebuttal) and typed edges |
| TF-IDF + cosine relevance                 | `rank_arguments`, `relevance` (uses `core.ai_logic.tfidf_fit/cosine`) | motion + card text → relevance score                                    |
| Greedy diversity selection                | `select_reasons`                                                      | ranked cards → three reasons covering different domains                 |
| Minimax with alpha-beta pruning           | `alpha_beta`, `simulate_attacks`                                      | argument graph → worst attack path, defence path, case value            |
| NLP similarity scoring                    | `evaluate_text`                                                       | user rebuttal → logic / evidence / relevance / rebuttal scores          |
| Rule-based fallacy detection              | `FALLACY_RULES`, `detect_fallacies`                                   | text → matched fallacies with snippets                                  |
| Argument strength model                   | `score_case`                                                          | reasons → 0–100 score with five sub-scores                              |

Everything runs locally: no LLM call, no telemetry, no internet dependency.

## 6. Project layout

```
28_debate_partner/
  app.py                  entry point + metadata + seed accounts
  core/                   shared infrastructure (store, server, launcher, mini_ai, ai_logic)
  domain/engine.py        24 argument cards, case builder, alpha-beta attack, scoring, fallacies, routes
  web/                    index.html, app.js, style.css, base.css, ui.js, vue.global.prod.js
  build.ps1               PyInstaller one-file build
  README.md / README.zh-CN.md
```

## 7. HTTP API

| Method & path                               | Purpose                                                                   |
|---------------------------------------------|---------------------------------------------------------------------------|
| `GET /api/engine/library?domain=&stance=`   | 24 argument cards + domain list                                           |
| `POST /api/engine/case`                     | `{topic_en,topic_zh,stance,lang}` → claim, reasons, graph, score, outline |
| `POST /api/engine/attack`                   | same body → three attacks, defences, worst-case value                     |
| `POST /api/engine/debate`                   | `{...,rounds,message}` → turns + evaluation of the message                |
| `POST /api/engine/score`                    | `{...,text}` → score card + fallacies + advice                            |
| `GET /api/engine/history`                   | cases / attacks / debates / scores of the current user                    |
| `POST /api/auth/login`                      | `{username,password}` → `{token,user}`                                    |
| `GET/POST/PATCH/DELETE /api/admin/users...` | administrator user management                                             |
| `GET /api/admin/audit`, `/api/admin/stats`  | audit log and analytics                                                   |
| `GET /api/health`                           | liveness probe used by the single-instance launcher                       |

Example:

```powershell
$body = '{"topic_en":"AI does more good than harm","stance":"pro","lang":"en"}'
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:17858/api/engine/attack -ContentType application/json -Body $body
```

## 8. Troubleshooting

- **Window does not open**: Edge/Chrome missing → the app falls back to the default browser.
  The server keeps running; open `http://127.0.0.1:17858/` manually.
- **Port already used**: the launcher reuses the port if it is this app (single instance), otherwise
  scans the next 29 ports. The actual port is written to `data/logs/app.log`.
- **Too few attacks**: the opponent can only attack each reason once, so a three-reason case yields
  three attacks by construction.
- **Score feels harsh**: the score is a heuristic over content words, evidence markers and cosine
  relevance; a one-sentence rebuttal normally lands around 40–55.
- **Antivirus flags a PyInstaller EXE**: add an exclusion; the binary contains only the bundled
  Python runtime and this project's code.

## 9. Academic integrity note

The 24 argument cards are written for teaching, not copied from a specific publication; evidence is
phrased as reasoning or widely documented examples rather than fabricated citations. The search,
similarity and fallacy detection are real implementations computed at request time.
