# Accessible Navigation — AI Introduction Final Practice (Project 14)

A bilingual, fully offline route planner that treats accessibility as a **constraint**, not an
afterthought: the same 12×12 campus map is re-priced for wheelchair users, visually impaired
travellers and older adults, then searched with A\* and validated against explicit constraints.

- **Backend**: Python 3.11+ / Flask, pure-Python algorithms (no external map API, no network).
- **Frontend**: Vue 3 (local build), hand-written SVG map and charts, English default + 中文.
- **Desktop + Web in one binary**: the EXE listens on `0.0.0.0:17844` and opens a chromeless
  Edge/Chrome window; closing the window keeps the server running.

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
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only
```

Open <http://127.0.0.1:17844/> locally or `http://<LAN-IP>:17844/` from another device.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\AccessNav.exe` (single file, embeds CPython, Flask, the AI modules, the Vue frontend
and `App.ico`). Runtime data is written next to the EXE (`data/app.db`, `data/logs/app.log`,
`data/browser_profile/`); on a read-only folder it moves to
`%LOCALAPPDATA%\AI101FinalPractice\ai101_14_access_nav\`.

## 4. Features

### Route planner

- 12×12 SVG campus map: walkways, stairs, elevator, accessible restrooms, tactile paving, rest area,
  buildings and dynamically reported obstacles.
- Three traveller personas, each with its own cost function **and** constraint set.
- A\* search on a weighted grid; the admissible Manhattan heuristic is scaled by the minimum step
  cost so the first goal pop is provably optimal.
- Turn-by-turn guidance (direction + metres + surface + nearest landmark) with browser TTS
  (`speechSynthesis`) and a global "read aloud" switch.
- Constraint checklist per persona (no stairs, elevator link, facility nearby, tactile coverage,
  stairs limit, longest gap between rest points) with numeric evidence.
- Search visualisation: explored nodes are shaded, so the difference between personas is visible.
- Obstacle workflow: tap a cell → describe it → naive Bayes classifies it, a rule engine raises the
  severity, and the route is recomputed immediately. A "simulate sensor obstacle" button injects
  random sensor events, "clear obstacles" restores the original map.

### Facilities, history, settings

- Six accessible facilities with floor, opening hours and detail modal.
- History of planned routes and obstacle reports, deletable per row.
- Password change, language/theme switch, feedback, local-data reset.

### Administrator console

- User CRUD with role control, disable, password reset, last-admin protection.
- Audit log with CSV export.
- Analytics: users, records, audit totals, action distribution chart, uptime.

## 5. How AI is applied (course requirement mapping)

| Method                          | Where                                               | Input → output                                                      |
|---------------------------------|-----------------------------------------------------|---------------------------------------------------------------------|
| A\* heuristic search            | `_astar_weighted()` in `domain/engine.py`           | weighted grid + personas → optimal path, cost, expanded nodes       |
| Admissible heuristic design     | `goal_h` inside `_astar_weighted()`                 | Manhattan distance × min step cost → lower bound on remaining cost  |
| Constraint satisfaction (CSP)   | `COSTS` (variable domains) + `_constraint_report()` | path + persona → per-constraint pass/fail with evidence             |
| Naive Bayes text classification | `OBSTACLE_CORPUS` + `classify_obstacle()`           | citizen/sensor report text → category, confidence, responsible team |
| Rule engine                     | `SEVERITY_KEYWORDS` + `classify_obstacle()`         | keywords + severity hint → 1–5 severity and priority                |
| Baseline comparison             | `astar_grid()` from `core/ai_logic.py`              | binary passability grid → shortest able-bodied path length          |

Everything runs locally: no LLM call, no telemetry, no internet dependency.

## 6. Project layout

```
14_access_nav/
  app.py                  entry point, META (name, tagline, port, AI methods), seed accounts
  core/                   shared infrastructure (store, server factory, launcher, mini_ai, ai_logic)
  domain/engine.py        map, personas, A*, CSP, naive Bayes, Flask blueprint `bp`
  web/                    index.html, app.js, style.css, base.css, ui.js, vue.global.prod.js
  build.ps1               PyInstaller packaging
  README.md / README.zh-CN.md
```

## 7. HTTP API

| Method & path                                                      | Purpose                                                                   |
|--------------------------------------------------------------------|---------------------------------------------------------------------------|
| `POST /api/auth/login`                                             | `{username,password}` → `{token,user}`                                    |
| `GET /api/engine/map`                                              | grid cells, legend, personas, facilities, current obstacles               |
| `POST /api/engine/route`                                           | `{profile,start,goal}` → path, steps, constraints, summary                |
| `POST /api/engine/obstacle`                                        | `{cell,description,severity,profile}` → classification + re-planned route |
| `POST /api/engine/obstacle/random`                                 | `{profile,seed?}` → random sensor obstacle + new route                    |
| `POST /api/engine/obstacle/clear`                                  | remove every reported obstacle, restore the default route                 |
| `GET /api/engine/facilities`                                       | facilities with distance from the entrance                                |
| `GET /api/engine/history`                                          | planned routes and obstacle reports of the current user                   |
| `GET /api/engine/summary`                                          | KPI counters used by the header cards                                     |
| `GET/POST/PATCH/DELETE /api/admin/users...`                        | administrator user management                                             |
| `GET /api/admin/audit`, `/api/admin/audit.csv`, `/api/admin/stats` | audit and analytics                                                       |
| `GET /api/health`                                                  | liveness probe used by the single-instance launcher                       |

All responses follow `{"ok": true, "data": ...}`; errors return `{"ok": false, "error": "..."}` with a 4xx status.

## 8. Troubleshooting

- **Window does not open**: Edge/Chrome missing → the launcher falls back to the default browser;
  open `http://127.0.0.1:17844/` manually.
- **Port already in use**: the launcher reuses the port when it is this app (single instance),
  otherwise it scans the next 29 ports and logs the actual one in `data/logs/app.log`.
- **No speech**: `speechSynthesis` needs a system voice for `en-US` / `zh-CN`; the text instructions
  still work and every step has its own "read" button.
- **Antivirus flags the EXE**: add an exclusion; the binary is unsigned but only bundles Python,
  Flask and this project.
- **Forgot the admin password**: stop the app, delete `data/app.db` (data loss) and restart to
  recreate the seed accounts, or keep a second admin account in advance.

## 9. Design notes

- Obstacles live in memory (per process) so a demo can be reset instantly; history and accounts are
  persisted in SQLite.
- Cell size is 6 m, so every distance shown is a real-world estimate rather than a grid count.
- Every constraint reports its own evidence ("stairs on route: 0"), which keeps the planner honest:
  the UI never claims compliance without a number behind it.
