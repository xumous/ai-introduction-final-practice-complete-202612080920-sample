# Hangzhou Trip Planner — AI Introduction Final Practice (Project 11)

An offline, full-stack trip planner that turns "3 days in Hangzhou with my parents, nature and food"
into a realistic day-by-day itinerary: real roads, real opening hours, real crowd curves and a budget
you can actually afford.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), pure-Python algorithms (no numpy, no network).
- **Frontend**: Vue 3 (`vue.global.prod.js`, local file), hand-written SVG map and charts, bilingual EN/ZH.
- **Desktop + web in one binary**: the EXE starts the HTTP server on `0.0.0.0:17841` and opens a
  chromeless Edge app window. Closing the window does **not** stop the backend.

## 1. Demo accounts

| Role  | Username  | Password       |
|-------|-----------|----------------|
| Admin | `admin`   | `Admin@2026`   |
| User  | `student` | `Student@2026` |

Registration is open on the sign-in screen. Administrators can create, disable, reset and delete
accounts (the last active administrator is protected by the shared backend).

## 2. Run from source

```powershell
# in this folder
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only (no window)
```

Open <http://127.0.0.1:17841/> locally, or `http://<LAN-IP>:17841/` from another device.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\HangzhouPlanner.exe` (~14–15 MB) with `App.ico` embedded. Runtime data is created next to
the EXE (`data\app.db`, `data\logs\app.log`, `data\browser_profile\`).

## 4. Features

### Planner

- **18 built-in Hangzhou attractions** with coordinates, suggested duration, opening hours, ticket
  price, audience tags (seniors / children / couples), indoor/outdoor flag and a 24-hour crowd curve:
  West Lake, Lingyin Temple, Leifeng Pagoda, Songcheng, Hefang Street, Xixi Wetland, Liangzhu,
  Grand Canal, Longjing Village, Jiuxi Streams, Zhejiang Provincial Museum, China Academy of Art,
  Xianghu Lake, Qiandao Lake, Liuhe Pagoda, Yuewang Temple, Southern Song Imperial Street, Chenghuang Pavilion.
- **Preferences**: 1–5 days, pace (relaxed 3 / standard 4 / packed 5 stops per day), companions,
  interests (9 tags), per-person budget, start hotel (4 presets) and departure hour.
- **Day-by-day timeline**: transfers (mode, minutes, km), waiting for opening, lunch, crowd-avoidance
  breaks, visits with predicted crowd index and a local tip; a warning list for closing time / crowds.
- **SVG route map** with West Lake as water, dashed A* legs, numbered stops coloured per day.
- **Budget card**: tickets, local transport, meals, 8 % buffer, per-day average, remaining budget.
- **Regenerate** produces an alternative plan (deterministic perturbation, no randomness at runtime).
- **Export** JSON (full report) and CSV (timeline).
- **Crowd forecast** page: choose an attraction and an hour, see the predicted index, the quietest
  two-hour window, the regression coefficients and R², plus observed vs modelled 24-hour curves.
- **History** page: every generated plan is stored per account and can be reloaded into the form.
- Bilingual UI (English default, one click 中文), dark/light theme, password change, feedback.

### Administrator console

- User CRUD with role control, account disable, password reset, last-admin protection.
- Audit log (logins, plans, admin actions) with CSV export.
- Analytics dashboard: users, records, audit totals, action distribution, uptime.

## 5. How AI is applied (course requirement mapping)

| Method                               | Code location                                                                  | Input → output                                                                                                                                                                                                                                                               |
|--------------------------------------|--------------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **A\* heuristic search**             | `domain/engine.py` → `astar_grid_path()`, `travel_between()`                   | grid start/goal cells → shortest path cells, km, expanded node count. The city is a 30 × 28 grid (~0.93 × 1.07 km per cell); West Lake is an elliptical obstacle, so routes bend around the water. Heuristic = Euclidean distance × minimum cell cost, therefore admissible. |
| **TSP nearest neighbour + 2-opt**    | `optimize_order()` (uses `core.ai_logic.tsp_nearest_neighbor`, `tsp_two_opt`)  | hotel + day attractions → visiting order, travel minutes before/after, improvement %. Travel minutes come from A* legs, so the tour optimises real time, not straight lines.                                                                                                 |
| **Harmonic linear regression**       | `crowd_model()`, `predict_crowd()` (uses `core.mini_ai.linear_regression_fit`) | 24 hourly observations → sin/cos + trend features → fitted coefficients, R², residual std, prediction for any hour. Verified R² 0.92–0.98 for the built-in curves.                                                                                                           |
| **Heuristic time-window scheduling** | `simulate_day()`, `schedule_day()`                                             | order + departure hour → timeline with opening hours, meals, crowd-shift breaks; objective = late penalty + crowd exposure + travel load; the scheduler compares up to 36 variants (6 departure times × up to 3 orders).                                                     |
| **Feature-based scoring**            | `score_attraction()`, `pick_day_pool()`                                        | preferences → per-attraction score with human-readable reasons; day pool grows greedily with a distance penalty (spatially clustered days).                                                                                                                                  |
| **Constraint pruning**               | `plan_trip()`                                                                  | if a day ends after the pace deadline, the longest leg is dropped and the day is re-scheduled (max 6 attempts).                                                                                                                                                              |

All computations happen locally: no map API, no weather API, no LLM call.

## 6. Project layout

```
11_hangzhou_planner/
  app.py                  entry point + META + seed accounts
  core/                   shared infrastructure (store, server, launcher, mini_ai, ai_logic)
  domain/engine.py        18 attractions, A*, TSP, crowd regression, scheduler, routes
  web/app.js              full Vue application (login, planner, crowd, history, settings, admin)
  web/style.css           project styles (map, timeline, budget bars, responsive)
  web/index.html, base.css, ui.js, vue.global.prod.js
  build.ps1 / App.ico
  README.md / README.zh-CN.md
```

## 7. HTTP API

| Method & path                                                         | Purpose                                                                                                                         |
|-----------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------|
| `POST /api/engine/plan`                                               | `{days, pace, companions[], interests[], budget, hotel, start_hour, nonce}` → itinerary, budget, map, alerts, algorithm metrics |
| `GET /api/engine/attractions`                                         | 18 attractions with crowd curves, hotels, interests, paces, companions                                                          |
| `GET /api/engine/crowd?attraction=west_lake&hour=14`                  | crowd index for one hour + full series + regression model                                                                       |
| `GET /api/engine/crowd?attraction=west_lake`                          | whole 24-hour series (no `hour` parameter)                                                                                      |
| `GET /api/engine/options`                                             | form bootstrap data (hotels, interests, paces, companions, attractions)                                                         |
| `GET /api/engine/history`                                             | this account's saved plans                                                                                                      |
| `POST /api/auth/login`, `GET /api/auth/me`, `POST /api/auth/password` | shared authentication                                                                                                           |
| `GET/POST/PATCH/DELETE /api/admin/users...`                           | administrator user management                                                                                                   |
| `GET /api/admin/audit`, `/api/admin/stats`, `/api/admin/audit.csv`    | audit and analytics                                                                                                             |
| `GET /api/health`                                                     | liveness probe used by the single-instance launcher                                                                             |

Errors are always `{"ok": false, "error": "..."}` with a 4xx status; successes are `{"ok": true, "data": ...}`.

## 8. Troubleshooting

- **Window does not open**: Edge/Chrome missing → falls back to the default browser; the server keeps
  running, open `http://127.0.0.1:17841/` manually.
- **Port already in use**: the launcher reuses the port when it is this app (single instance),
  otherwise it scans the next 29 ports; the actual port is written to `data/logs/app.log`.
- **Antivirus flags the EXE**: add an exclusion; the binary is unsigned but only bundles CPython,
  Flask and this project's code.
- **Forgot the admin password**: stop the app, delete `data/app.db` (data loss) and restart to reseed.

## 9. Design notes

- Crowd curves are generated deterministically from a Gaussian peak + baseline, so every run and every
  machine sees exactly the same data (reproducibility matters for grading).
- The TSP tour is closed (returns to the hotel), matching how tourists actually end their day.
- Qiandao Lake lies outside the 30 × 28 grid, so it is handled by a documented fallback (road distance
  × 1.25, coach mode) instead of A* — the UI shows the transport mode so the difference is visible.
