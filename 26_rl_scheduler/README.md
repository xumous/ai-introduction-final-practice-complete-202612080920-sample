# RL Delivery Scheduler — AI Introduction Final Practice (Project 26)

An offline simulator in which a courier **learns** a 10×10 city grid with tabular Q-learning,
while a linear regression prices dynamic congestion and Dijkstra provides the exact optimum.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), hand-written RL and graph search (no scikit-learn, no network).
- **Frontend**: Vue 3 (local `vue.global.prod.js`), hand-written SVG charts, bilingual EN/ZH.
- **Desktop + Web in one binary**: the packaged EXE starts the HTTP server on `0.0.0.0:17856` and opens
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

Open <http://127.0.0.1:17856/> locally, or `http://<LAN-IP>:17856/` from another device.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\RLScheduler.exe`. Runtime data (`data/app.db`, `data/logs/app.log`) is created next to
the EXE, or under `%LOCALAPPDATA%\AI101FinalPractice\ai101_26_rl_scheduler\` when the folder is read-only.

## 4. Features

### Simulator (main panel)

- Hyper-parameter controls: **episodes (50–800), α, γ, ε, hour of day**, all validated on the client
  and clamped again on the server.
- 10×10 city grid: buildings, five delivery hubs, cost heat (violet = congested), start/goal markers
  and an animated courier dot.
- Learning curve (per-episode return, moving average) drawn as inline SVG.
- Metric cards: success rate, greedy path steps, path cost, Dijkstra cost, gap to optimal, learned
  state-action pairs.
- Route replay: step-by-step animation of the learned policy.
- **Disruption injection**: click cells to mark *sudden congestion* or *road closed*, then press
  “Inject & replan”. The agent retrains in the modified city and the UI shows the detour, the new
  cost and the extra cost caused by the disruption.

### Policy & congestion page

- Policy heat map: cell opacity = normalised state value, arrow = greedy action, number = max Q.
- Congestion model card: R², sample count and the recovered regression coefficients
  (morning peak, evening peak, centrality, intercept).
- 24-hour average congestion bar chart, so the effect of peak hours is visible.

### Benchmark page

- Side-by-side Q-learning vs Dijkstra on the same city and hour: cost, steps, states updated,
  nodes settled, and which route is cheaper.

### History, settings and administration

- History of training runs and delivery replays per account, with delete.
- Password change, language (EN default / 中文), dark-light theme, feedback.
- Admin: user CRUD, audit log with CSV export, analytics dashboard.

## 5. How AI is applied (course requirement mapping)

| Method                          | Code location                                   | Input → Output                                             |
|---------------------------------|-------------------------------------------------|------------------------------------------------------------|
| Tabular Q-learning (TD update)  | `domain/engine.py :: train_q_learning`          | episodes, α, γ, ε → Q table, reward curve, success rate    |
| ε-greedy exploration with decay | `train_q_learning` / `_greedy_action`           | episode index → exploration probability                    |
| Greedy policy rollout           | `rollout`, `policy_snapshot`                    | Q table → path, cost, value/arrow grids                    |
| Dijkstra shortest path          | `dijkstra_plan` (uses `core.ai_logic.dijkstra`) | weighted grid graph → optimal path, cost, settled nodes    |
| Linear regression congestion    | `_fit_congestion_model`, `congestion_factor`    | `[am_peak, pm_peak, centrality]` → congestion multiplier   |
| Dynamic replanning              | `/api/engine/simulate`                          | injected blocked/slow cells → retrained route + extra cost |

Everything runs locally: no LLM call, no telemetry, no internet dependency.

## 6. Project layout

```
26_rl_scheduler/
  app.py                  entry point + metadata + seed accounts
  core/                   shared infrastructure (store, server, launcher, mini_ai, ai_logic)
  domain/engine.py        Q-learning, Dijkstra, congestion regression, Flask routes
  web/                    index.html, app.js, style.css, base.css, ui.js, vue.global.prod.js
  build.ps1               PyInstaller one-file build
  README.md / README.zh-CN.md
```

## 7. HTTP API

| Method & path                               | Purpose                                                                          |
|---------------------------------------------|----------------------------------------------------------------------------------|
| `POST /api/engine/train`                    | `{episodes,alpha,gamma,epsilon,hour,injections}` → curve, policy, path, baseline |
| `POST /api/engine/simulate`                 | same body → per-step frames + replanned route after disruption                   |
| `GET /api/engine/compare`                   | `?hour=&episodes=` → Q-learning vs Dijkstra metrics                              |
| `GET /api/engine/congestion`                | 24-hour congestion curve + regression coefficients                               |
| `GET /api/engine/history`                   | training / replay records of the current user                                    |
| `POST /api/auth/login`                      | `{username,password}` → `{token,user}`                                           |
| `GET/POST/PATCH/DELETE /api/admin/users...` | administrator user management                                                    |
| `GET /api/admin/audit`, `/api/admin/stats`  | audit log and analytics                                                          |
| `GET /api/health`                           | liveness probe used by the single-instance launcher                              |

Example:

```powershell
$body = '{"episodes":300,"alpha":0.15,"gamma":0.92,"epsilon":0.15,"hour":8}'
Invoke-RestMethod -Method Post -Uri http://127.0.0.1:17856/api/engine/train -ContentType application/json -Body $body
```

## 8. Troubleshooting

- **Window does not open**: Edge/Chrome missing → the app falls back to the default browser.
  The server keeps running; open `http://127.0.0.1:17856/` manually.
- **Port already used**: the launcher reuses the port if it is this app (single instance), otherwise
  scans the next 29 ports. The actual port is written to `data/logs/app.log`.
- **Training looks slow**: 800 episodes on a 10×10 grid still finish in well under a second; if the
  browser feels sluggish, reduce episodes to 200.
- **Antivirus flags a PyInstaller EXE**: add an exclusion; the binary contains only the bundled
  Python runtime and this project's code.
- **Forgot admin password**: stop the app, delete `data/app.db` (data loss) and restart — seed
  accounts are recreated.

## 9. Academic integrity note

The congestion data is synthetic (deterministic, seeded) so the demo is reproducible offline.
The reinforcement learning, graph search and regression are real implementations, not scripted
animations: every curve, path and coefficient you see is computed at request time.
