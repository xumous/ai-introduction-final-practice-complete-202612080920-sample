# Agri Price Forecast — AI Introduction Final Practice (Project 19)

An offline price-forecasting workbench for agricultural produce. Sixty days of deterministic prices and
weather drive a weather-aware linear regression with autoregressive lags; the app forecasts seven days
ahead with a 95% interval, recommends a selling/harvest window, and backtests the model honestly.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), pure-Python regression and statistics.
- **Frontend**: Vue 3 (local `vue.global.prod.js`), hand-written SVG band chart, bilingual EN/ZH.
- **Desktop + Web in one binary**: the EXE serves `0.0.0.0:17849` and opens a chromeless Edge app window.

## 1. Demo accounts

| Role  | Username  | Password       |
|-------|-----------|----------------|
| Admin | `admin`   | `Admin@2026`   |
| User  | `student` | `Student@2026` |

## 2. Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only
```

Open <http://127.0.0.1:17849/>.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\AgriPrice.exe`. Runtime data goes to `data/` next to the EXE (or `%LOCALAPPDATA%`).

## 4. Features

### Market coverage

- Five crops: leafy greens, tomato, Lin'an hickory, citrus, tea.
- Three markets: Hangzhou wholesale, Yuhang farmers market, Lin'an origin market.
- Fifteen crop × market series, each with 60 days of price, temperature, rainfall and humidity.
- Every series is generated deterministically from a fixed seed, so the demo is reproducible offline.

### Forecast

- Features: lag-1/2/3 prices, MA3, MA7, temperature, rainfall, humidity and day-of-week sin/cos.
- Ridge-regularised multiple linear regression, then recursive one-step forecasting for seven days
  (each prediction is fed back into the lag window).
- 95% interval from the residual standard deviation, widened by `sqrt(1 + h/7)` with the horizon.
- Chart with history, forecast, shaded interval band and a today divider.
- Daily table with price, interval, day-on-day change and weather.
- Recommendation: best selling day, harvest window (one day earlier for perishable crops), revenue
  today vs the best day, and the expected extra revenue for a user-supplied volume.

### Validation

- Backtest: train on days 1–50, then predict days 51–60 one step ahead with the true lags.
- R², MAE, MAPE and RMSE plus an actual-vs-predicted chart, so the user can see how much to trust the point forecast.
- Daily volatility and annualised volatility (`σ_daily × √252`).

### Account features

- Forecast history (crop, market, volume, best day, R²), load-back and delete.
- Password change, light/dark theme, EN/ZH switch, feedback.
- Administrator console: user CRUD, disable, reset, audit log with CSV export, analytics.

## 5. How AI is applied (course requirement mapping)

| Method                                  | Code location                                            | Input → Output                                             |
|-----------------------------------------|----------------------------------------------------------|------------------------------------------------------------|
| Multiple linear regression with weather | `domain/engine.py` → `build_features()`, `train_model()` | 10 features → next-day price                               |
| Autoregressive recursive forecasting    | `forecast_next()`                                        | 60 prices + 7-day weather → 7 prices                       |
| Moving averages                         | `build_features()` (MA3 / MA7)                           | price window → two smoothed features                       |
| 95% interval estimation                 | `interval()`                                             | residual σ, step → lower/upper bound                       |
| Rolling backtest                        | `backtest()`                                             | first 50 days train, days 51–60 test → R², MAE, MAPE, RMSE |
| Volatility analysis                     | `daily_volatility()`                                     | 60 prices → daily and annualised volatility                |

## 6. Project layout

```
19_agri_price/
  app.py                  entry point + metadata + seed accounts
  core/                   shared infrastructure
  domain/engine.py        data generation, regression, intervals, backtest, routes
  web/                    index.html, app.js, style.css, base.css, ui.js, vue.global.prod.js
  build.ps1 / App.ico     packaging
  README.md / README.zh-CN.md
```

## 7. HTTP API (selected)

| Method & path                               | Purpose                                                                             |
|---------------------------------------------|-------------------------------------------------------------------------------------|
| `GET /api/engine/crops`                     | crops, markets and 15 latest-price snapshots                                        |
| `POST /api/engine/forecast`                 | `{crop,market,volume}` → history, 7-day forecast, interval, recommendation, metrics |
| `POST /api/engine/backtest`                 | `{crop,market}` → test-window metrics and actual/predicted series                   |
| `GET /api/engine/history`                   | saved forecasts for the current account                                             |
| `GET/POST/PATCH/DELETE /api/admin/users...` | administrator user management                                                       |
| `GET /api/admin/audit`, `/api/admin/stats`  | audit trail and analytics                                                           |
| `GET /api/health`                           | liveness probe                                                                      |

## 8. Troubleshooting

- **Window does not open**: Edge/Chrome missing → falls back to the default browser; open the URL manually.
- **Port already used**: the launcher reuses the port when it is this app, otherwise scans the next 29 ports.
- **Forecast looks flat**: the synthetic series is seasonal plus weather-driven; flat stretches are expected.
- **Antivirus flags the EXE**: PyInstaller binaries are unsigned; add an exclusion.
- **Forgot admin password**: stop the app, delete `data/app.db` and restart (data loss).
