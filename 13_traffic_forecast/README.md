# Traffic Forecast — AI Introduction Final Practice (Project 13)

An offline traffic prediction and route-guidance console: a 12-node / 20-link Hangzhou network with 48
speed samples per link, an autoregressive forecast of the next hour, Dijkstra routing on current vs
predicted speeds, incident injection and z-score anomaly alerts.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), pure-Python algorithms (no numpy, no network).
- **Frontend**: Vue 3 (local `vue.global.prod.js`), hand-written SVG network map and charts, bilingual EN/ZH.
- **Desktop + web in one binary**: the EXE serves `0.0.0.0:17843` and opens a chromeless Edge window.

## 1. Demo accounts

| Role  | Username  | Password       |
|-------|-----------|----------------|
| Admin | `admin`   | `Admin@2026`   |
| User  | `student` | `Student@2026` |

The `admin` account additionally sees **Network parameters**, where speed limits and lane counts can be
overridden per link.

## 2. Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only
```

Open <http://127.0.0.1:17843/>.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\TrafficForecast.exe` (~14–15 MB with `App.ico`).

## 4. Features

- **Built-in network**: 12 nodes (West Lake, Wulin Square, Gongshu, Chengbei, Xixi, Qianjiang New City,
  Binjiang, Liuhe Pagoda, Zhijiang, Xiaoshan, Jiubao, Xiaoshan Airport) and 20 links, each with length,
  speed limit, lane count and **48 historical speed samples** (10-minute interval, 07:00 → 14:50).
- **Forecast**: AR(3) autoregressive model, 6 steps (one hour) ahead, per link, with R², residual σ and
  coefficients; congestion index 0–100 derived from the speed ratio; link table with now/next-hour
  indices, level, trend and anomaly count.
- **Route induction**: choose origin/destination, optionally avoid links; the page shows the fastest
  route **now** and the fastest route **under the forecast**, with per-leg breakdown, total minutes,
  whether the route changes, and the induction gain in minutes.
- **Incident injection**: close or restore any link; every route is recomputed around it and the alert
  stream updates immediately. Closed links are persisted in SQLite.
- **Alert stream**: severe/heavy congestion, speed anomalies (|z| ≥ 2.5) and incidents, severity-sorted.
- **SVG network map**: links coloured by predicted congestion (green → yellow → orange → red), closed
  links dashed grey, current route in amber, induced route in dashed blue.
- **Prediction detail**: observed (moving-average smoothed) vs forecast curve for the selected link.
- **History**: route queries and incident injections per account.
- **Admin**: network parameters, user management, audit log with CSV export, analytics.
- Bilingual UI (English default), dark/light theme, password change, feedback.

## 5. How AI is applied (course requirement mapping)

| Method                         | Code location                                                             | Input → output                                                                                                                                                               |
|--------------------------------|---------------------------------------------------------------------------|------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Autoregressive forecasting** | `domain/engine.py` → `forecast_edge()` (uses `core.ai_logic.ar_forecast`) | last 48 speeds of a link → features `[s(t-3), s(t-2), s(t-1)]` → ridge regression → 6 recursive predictions + R² + residual σ + coefficients.                                |
| **Dijkstra routing**           | `_build_graph()`, `route_between()` (uses `core.ai_logic.dijkstra`)       | adjacency with edge weight = travel minutes derived from the speed map → shortest path, total minutes, per-leg detail. Run twice: on current speeds and on predicted speeds. |
| **Z-score anomaly detection**  | `zscore_anomalies()` call inside `forecast_edge()`                        | 48 speeds → points with \|z\| ≥ 2.5 → anomaly list shown in the table, the detail card and the alert stream.                                                                 |
| **Moving average**             | `core.ai_logic.moving_average` call in `forecast_edge()`                  | raw speeds → 3-point smoothed series (last 12 points drawn next to the forecast).                                                                                            |
| **Congestion index mapping**   | `congestion_index()`, `level_of()`                                        | speed + limit → 0–100 index via `(1 - v/v0)^1.15 × 118` and a four-level label.                                                                                              |
| **Incident reasoning**         | `compare_routes()`, `incident()`                                          | closed links removed from the graph, all routes recomputed, alerts regenerated.                                                                                              |

Everything runs locally — no map provider, no live traffic API, no LLM.

## 6. Project layout

```
13_traffic_forecast/
  app.py                  entry point + META + seed accounts
  core/                   shared infrastructure (store, server, launcher, mini_ai, ai_logic)
  domain/engine.py        12 nodes, 20 links, 48-sample series, AR forecast, Dijkstra, anomalies, routes
  web/app.js              full Vue application (live network, history, settings, admin, parameters)
  web/style.css           project styles (map, route cards, alert stream, table, responsive)
  build.ps1 / App.ico
  README.md / README.zh-CN.md
```

## 7. HTTP API

| Method & path                                                         | Purpose                                                                         |
|-----------------------------------------------------------------------|---------------------------------------------------------------------------------|
| `GET /api/engine/network`                                             | nodes, links (with 48-sample series), incidents, parameters                     |
| `POST /api/engine/forecast`                                           | `{}` → all links' 6-step forecast + alerts + summary; `{edge:"E04"}` → one link |
| `POST /api/engine/route`                                              | `{from, to, avoid[]}` → now/future routes, per-leg detail, gain, alerts         |
| `POST /api/engine/incident`                                           | `{edge, action:"close"\|"restore", severity}` → new alerts + state              |
| `PATCH /api/engine/params`                                            | admin only: `{edge, limit, lanes}` → effective parameters                       |
| `GET /api/engine/options`                                             | nodes and links for form dropdowns                                              |
| `GET /api/engine/history`                                             | route queries and incidents of this account                                     |
| `POST /api/auth/login`, `GET /api/auth/me`, `POST /api/auth/password` | shared authentication                                                           |
| `GET/POST/PATCH/DELETE /api/admin/users...`                           | administrator user management                                                   |
| `GET /api/admin/audit`, `/api/admin/stats`, `/api/admin/audit.csv`    | audit and analytics                                                             |
| `GET /api/health`                                                     | liveness probe                                                                  |

Success: `{"ok": true, "data": ...}`; failure: `{"ok": false, "error": "..."}` with 4xx (409 when every
route is closed).

## 8. Troubleshooting

- **Route says "no route available"**: all links between the two nodes are closed — restore an incident
  in the panel (409 is returned by the API).
- **Forecast values look flat**: the built-in series end at 14:50, before the wide afternoon peak at
  ~15:20, so the 6-step forecast is a rising segment; this is intentional so the prediction has signal.
- **Port in use**: the launcher reuses the port if it is this app, otherwise scans the next 29 ports.
- **Forgot admin password**: delete `data/app.db` and restart (this also clears incidents/parameters).

## 9. Design notes

- Speeds are generated with a fixed seed per link (Gaussian morning + afternoon peaks with a per-link
  phase offset), so results are reproducible and different links genuinely trend differently — that is
  what makes the induced route differ from the current one on some origin/destination pairs.
- Link weights are travel **minutes**, not kilometres, so Dijkstra minimises time as a driver would.
- Incident and parameter state is stored in the shared `kv` table, therefore it survives EXE restarts.
