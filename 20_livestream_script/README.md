# Livestream Script Studio — AI Introduction Final Practice (Project 20)

An offline studio for rural e-commerce livestreaming: fill in one product form, get a six-segment
sales script you can read out loud, then rehearse against a simulated comment stream whose sentiment
is analysed line by line and whose replies are chosen by an epsilon-greedy multi-armed bandit.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), pure-Python AI algorithms (no scikit-learn, no network).
- **Frontend**: Vue 3 (local `vue.global.prod.js`), hand-written SVG charts, bilingual EN/ZH.
- **Desktop + Web in one binary**: the packaged EXE starts the HTTP server on `0.0.0.0:17850` and opens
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
# from this folder
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only (no window)
```

Open <http://127.0.0.1:17850/> locally, or `http://<LAN-IP>:17850/` from another device.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\LivestreamScript.exe` (~12–18 MB). It embeds CPython, Flask, the AI modules, the Vue
frontend and `App.ico`. Runtime data is created next to the EXE:

```
data/
  app.db            SQLite database (users, sessions, audit, records, kv)
  logs/app.log      rotating log
  browser_profile/  dedicated Edge profile for the desktop window
```

## 4. Features

### Script studio

- 12 built-in farm products (navel orange, Wuchang rice, Luochuan apple, Yunnan coffee, Qinling honey,
  Enshi tea, sweet potato, pomegranate, black fungus, Hainan pineapple, Ningxia goji, purple garlic);
  click one to fill the whole form.
- Product form with name / origin / pack size / price / selling points / audience / style
  (warm, expert, playful). Front-end validation on every field.
- Six segments — opening hook, pain point, proof of quality, limited offer, FAQ, call to action —
  each with three speakable lines, a highlighted main line, estimated speaking seconds and host tips.
- Inline editing of every line (Chinese and English separately), copy to clipboard,
  export Markdown / plain text / JSON, total speaking time and word count.
- Keyword chips extracted from the product name, selling points and audience.

### Live simulator

- A deterministic comment stream (5 emotions: praise, price objection, question, doubt, browsing)
  with 4 built-in bilingual comments per emotion.
- Every comment is scored by the sentiment analyser: polarity, score, confidence, per-word evidence,
  and the fine-grained emotion used to pick a reply.
- Recommended reply with strategy name, explore/exploit mode, expected reward and three alternatives;
  one click adopts a strategy and is recorded as one bandit pull.
- Live arm bars + bar chart; “Auto-run 20 rounds” plays a full rehearsal and updates the learner.

### Strategy lab

- Four arms: emotional resonance, scarcity promotion, authority proof, interactive question.
- Average reward per arm, pull counts, learning curve (reward per pull), epsilon value,
  the current best arm and the emotion-match rate of the sentiment analyser.
- Strategy × emotion fit matrix (the hidden environment) so the learner's preference is explainable.
- One-click reset of the learning state.

### History, settings and administration

- Every generated script is stored per account (product, style, segments, speaking time, keywords);
  export or delete any record.
- Password change, feedback, dark/light theme, English/Chinese switch.
- Admin console: user CRUD, audit log with CSV export, analytics dashboard with action distribution.

## 5. How AI is applied (course requirement mapping)

| Method                     | Where                                                                 | Input → Output                                                 |
|----------------------------|-----------------------------------------------------------------------|----------------------------------------------------------------|
| Template NLG               | `PATTERNS`, `SEGMENTS`, `build_script()` in `domain/engine.py`        | product slots → 6 segments × 3 bilingual lines + speaking time |
| Lexicon sentiment analysis | `ECOM_POSITIVE/NEGATIVE`, `analyze_comment()`                         | one comment → score ∈ [-1,1], polarity, hits, confidence       |
| Rule-based emotion tagging | `PRICE_HINTS`, `DOUBT_HINTS`, `QUESTION_HINTS` in `analyze_comment()` | comment text → price / doubt / question / praise / neutral     |
| Epsilon-greedy bandit      | `select_strategy()`, `apply_reward()`, `FIT` matrix                   | emotion + arm statistics → arm choice, reward, updated means   |
| Keyword extraction         | `extract_keywords()` from `core/ai_logic.py`                          | product text → weighted keyword list                           |
| Deterministic simulation   | `generate_comment()`, `reward_for()` with `random.Random(seed)`       | seed + step → reproducible comments and rewards                |

Everything runs locally: no LLM API call, no telemetry, no internet dependency.

## 6. HTTP API (selected)

| Method & path                               | Purpose                                                                     |
|---------------------------------------------|-----------------------------------------------------------------------------|
| `POST /api/auth/login`                      | `{username,password}` → `{token,user}`                                      |
| `GET /api/engine/products`                  | 12 built-in products + 3 livestream styles                                  |
| `POST /api/engine/generate`                 | `{product{...}}` → six-segment script, keywords, timing                     |
| `POST /api/engine/live/comment`             | `{product,step,session,emotion?}` → comment + sentiment + recommended reply |
| `POST /api/engine/live/reply`               | `{strategy,emotion,step,session}` → reward + updated arm statistics         |
| `POST /api/engine/live/auto`                | `{product,rounds,session}` → 20-step rehearsal trace                        |
| `GET /api/engine/strategies`                | arm means, pulls, learning curve, fit matrix                                |
| `POST /api/engine/strategies/reset`         | clear the bandit state of this account                                      |
| `GET /api/engine/history`                   | generated scripts of this account                                           |
| `GET/POST/PATCH/DELETE /api/admin/users...` | administrator user management                                               |
| `GET /api/admin/audit`, `/api/admin/stats`  | audit log and analytics                                                     |
| `GET /api/health`                           | liveness probe used by the single-instance launcher                         |

## 7. Project layout

```
20_livestream_script/
  app.py                  entry point + metadata + seed accounts
  core/                   shared infrastructure (store, server, launcher, mini_ai, ai_logic)
  domain/engine.py        script NLG + sentiment + bandit + routes
  web/                    index.html, app.js, style.css, base.css, ui.js, vue.global.prod.js
  build.ps1               packaging (single file, icon, web assets)
  README.md / README.zh-CN.md
```

## 8. Troubleshooting

- **Window does not open**: Edge/Chrome missing → the app falls back to the default browser.
  The server keeps running; open `http://127.0.0.1:17850/` manually.
- **Port already used**: the launcher reuses the port if it is this app (single instance), otherwise
  scans the next 29 ports. The actual port is written to `data/logs/app.log`.
- **Antivirus flags a PyInstaller EXE**: add an exclusion; the binary is unsigned but contains only
  the bundled Python runtime and this project's code.
- **Forgot admin password**: stop the app, delete `data/app.db` (data loss) and restart — seed accounts
  are recreated.

## 9. Notes on the data

Batch numbers, stock counters and reward values are **simulated demo data** produced by fixed seeds,
not real sales figures. The point of the exercise is the pipeline: form → generated script →
simulated audience → bandit update.
