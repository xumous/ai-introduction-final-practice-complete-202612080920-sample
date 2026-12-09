# Robo Advisor — AI Introduction Final Practice (Project 17)

An offline robo-advisor that turns an 8-question risk profile into a Markowitz portfolio, draws the
efficient frontier, and projects ten years of monthly contributions. Every number is computed locally;
there is no network call, no market-data feed and no LLM API.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), pure-Python numerical algorithms.
- **Frontend**: Vue 3 (local `vue.global.prod.js`), hand-written SVG charts, bilingual EN/ZH.
- **Desktop + Web in one binary**: the EXE serves `0.0.0.0:17847` and opens a chromeless Edge app window.
  Closing the window does not stop the backend.

## 1. Demo accounts

| Role  | Username  | Password       |
|-------|-----------|----------------|
| Admin | `admin`   | `Admin@2026`   |
| User  | `student` | `Student@2026` |

Registration is open on the sign-in screen; new accounts get the `user` role.

## 2. Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only
```

Open <http://127.0.0.1:17847/>.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\RoboAdvisor.exe` (single file, `App.ico`, embedded web assets). Runtime data is written to
`data/` next to the EXE (or `%LOCALAPPDATA%\AI101FinalPractice\ai101_17_robo_advisor\` when read-only).

## 4. Features

### Risk assessment

- Eight bilingual questions covering age, horizon, experience, drawdown tolerance, goal, income
  stability, reaction to a 15% drop and liquidity needs.
- Each option carries a 1–4 risk weight; the raw sum (8–32) is mapped linearly to a 0–100 score.
- Score → conservative / balanced / aggressive profile → risk-aversion λ (9.0 → 1.5) and a risk budget.

### Portfolio construction

- Five asset classes: money-market fund, bonds, CSI 300, global equity, gold, each with an expected
  return, volatility and a fixed correlation matrix.
- Constrained mean-variance optimisation `max μᵀw − λ/2·wᵀΣw` subject to `Σw = 1, w ≥ 0`, solved with
  projected gradient ascent (the constraint set has no closed form).
- Portfolio expected return, volatility, Sharpe ratio, 1-year 95% VaR.
- Per-asset weight, monthly contribution amount and a bilingual explanation.
- Efficient frontier by scanning λ ∈ [0.4, 20]; the current plan is highlighted.
- PCA (Jacobi eigen-decomposition) of the 5×5 covariance matrix: explained variance and factor loadings.
- Ten-year projection: monthly compounding plus contributions, then an ordinary least-squares fit that
  reports the trend slope and R².
- Eight built-in macro headlines scored by a dictionary sentiment analyser (negations and intensifiers
  included); the resulting score nudges each asset's expected return by at most ±1.2 percentage points.
- Explicit disclaimer: simulation for coursework only, not investment advice.

### Account features

- History of every optimisation (saved per user), delete, JSON export.
- Password change, light/dark theme, EN/ZH switch, feedback.
- Administrator console: user CRUD, disable, password reset, audit log with CSV export, analytics.

## 5. How AI is applied (course requirement mapping)

| Method                                           | Code location                                                      | Input → Output                                                     |
|--------------------------------------------------|--------------------------------------------------------------------|--------------------------------------------------------------------|
| Constrained Markowitz mean-variance optimisation | `domain/engine.py` → `solve_mean_variance()`, `optimize_weights()` | μ vector, Σ matrix, λ → 5 weights, return, volatility, Sharpe, VaR |
| Efficient frontier (λ sweep)                     | `efficient_frontier()`                                             | λ grid → 32 risk/return points                                     |
| PCA of the covariance matrix                     | `pca_factors()` using `core.mini_ai.jacobi_eigen`                  | Σ (5×5) → explained ratios, PC1/PC2 loadings                       |
| Linear regression projection                     | `build_projection()` using `linear_regression_fit` / `r2_score`    | monthly value series → trend, slope, R², end value                 |
| Dictionary sentiment analysis                    | `analyse_headlines()` using `core.ai_logic.sentiment_analyze`      | 8 headlines → score, matched words, per-asset return adjustment    |
| Risk scoring / profiling                         | `compute_profile()`, `build_traits()`                              | 8 answers → score, profile, λ, risk budget, traits                 |

## 6. Project layout

```
17_robo_advisor/
  app.py                  entry point + metadata + seed accounts
  core/                   shared infrastructure (store, server, launcher, mini_ai, ai_logic)
  domain/engine.py        all business logic and routes
  web/                    index.html, app.js, style.css, base.css, ui.js, vue.global.prod.js
  build.ps1 / App.ico     packaging
  README.md / README.zh-CN.md
```

## 7. HTTP API (selected)

| Method & path                               | Purpose                                                                               |
|---------------------------------------------|---------------------------------------------------------------------------------------|
| `GET /api/engine/questions`                 | the 8 bilingual assessment questions                                                  |
| `POST /api/engine/profile`                  | `{answers:[0..3 × 8]}` → score, profile, λ, risk budget                               |
| `POST /api/engine/optimize`                 | `{answers, monthly, years, sentiment}` → weights, reasons, PCA, projection, headlines |
| `GET /api/engine/frontier?risk_aversion=3`  | efficient-frontier points + current portfolio                                         |
| `GET /api/engine/headlines`                 | headline sentiment list and asset adjustments                                         |
| `GET /api/engine/history`                   | saved plans for the current account                                                   |
| `GET/POST/PATCH/DELETE /api/admin/users...` | administrator user management                                                         |
| `GET /api/admin/audit`, `/api/admin/stats`  | audit trail and analytics                                                             |
| `GET /api/health`                           | liveness probe used by the single-instance launcher                                   |

All successful responses use `{"ok": true, "data": ...}`; failures use `{"ok": false, "error": "..."}`
with a 4xx/5xx status.

## 8. Troubleshooting

- **Window does not open**: Edge/Chrome missing → the app falls back to the default browser. The server
  keeps running; open `http://127.0.0.1:17847/` manually.
- **Port already used**: the launcher reuses the port if it is this app, otherwise scans the next 29 ports.
  The actual port is written to `data/logs/app.log`.
- **Antivirus flags the EXE**: PyInstaller binaries are often unsigned; add an exclusion.
- **Forgot admin password**: stop the app, delete `data/app.db` (data loss) and restart — seed accounts
  are recreated.
