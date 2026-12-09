# Bargain Assistant — AI Introduction Final Practice (Project 25)

An offline negotiation coach for campus second-hand deals. Set your role, the asking price and your
**private** bottom line; the app computes the Rubinstein equilibrium, proposes a round-by-round strategy,
and negotiates with you in chat. Every counter-offer comes from a Monte Carlo tree search, never from a
script, and both sides' utility curves show who really wins.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), pure-Python game theory (no network, no LLM).
- **Frontend**: Vue 3 (local `vue.global.prod.js`), hand-written SVG charts, bilingual EN/ZH.
- **Desktop + web in one binary**: the EXE serves `0.0.0.0:17855` and opens a chromeless Edge/Chrome window.
  Closing the window does **not** stop the backend.

## 1. Demo accounts

| Role  | Username  | Password       |
|-------|-----------|----------------|
| Admin | `admin`   | `Admin@2026`   |
| User  | `student` | `Student@2026` |

Registration is open on the sign-in screen. Administrators can create, disable, reset and delete accounts
(the last active admin is protected).

## 2. Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only
```

Open <http://127.0.0.1:17855/>. The server binds `0.0.0.0`, so `http://<LAN-IP>:17855/` works too.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\BargainAssistant.exe` (single file, icon embedded, CPython + Flask + frontend inside).

## 4. Features

### Bargain table

- **Setup**: your role (buyer/seller), asking price, private bottom line, budget, patience (1–12 rounds) and
  item condition (new / like new / good / fair / poor). Four campus presets load realistic numbers.
- **Model card**: Rubinstein equilibrium price, bargaining zone (ZOPA), surplus, your discount factor,
  buyer surplus share, your bottom line (maskable) and the counterparty's reservation price.
- **Round-by-round plan**: opening offer, concession path and the "never cross this line" note.
- **Chat negotiation**: the counterparty opens, you make offers, it accepts or rejects with a bilingual
  reason, a counter-offer, the MCTS analysis and the minimax safe price. One click accepts the counter
  (blocked if it breaks your own bottom line) or rejects it and gets the next suggested price.
- **Utility curves**: buyer and seller utility over the price range, plus the offer path and the full
  offer history table.
- **Game theory explanation**: ZOPA, Rubinstein share, MCTS and minimax in plain language.
- **Summary**: deal price, rounds, both utilities, surplus split, deviation from equilibrium and a verdict
  that says whether patience paid off.
- **Privacy switch**: hide your bottom line on screen so nobody reads it over your shoulder.
- JSON report export, local history, bilingual UI (English default), dark/light theme.

### Administrator console

- User CRUD, audit log with CSV export, analytics dashboard with action distribution.

## 5. How AI is applied (course requirement mapping)

| Method                                | Where                                                     | Input → output                                                       |
|---------------------------------------|-----------------------------------------------------------|----------------------------------------------------------------------|
| Rubinstein bargaining                 | `build_model()` via `core.ai_logic.rubinstein_bargaining` | discount factors + surplus → equilibrium share and equilibrium price |
| Utility functions                     | `buyer_utility()`, `seller_utility()`, `utility_curves()` | price + ZOPA → normalised utility (0..1) for each side               |
| Concession scheduling                 | `build_plan()`                                            | role + patience + equilibrium → per-round target prices              |
| Monte Carlo tree search               | `mcts_counter()` via `core.ai_logic.mcts`                 | 12-point discrete offer grid + simulated opponent → counter-offer    |
| Minimax over scenarios                | `minimax_safe()`                                          | 5 opponent-threshold scenarios → conservative safe price             |
| Opponent modelling from public offers | `estimate_opponent()`                                     | observed offers only (never your bottom line) → estimated ceiling    |
| Rule-based acceptance                 | `decide()`                                                | offer vs. own reservation + round progress → accept / reject         |
| Template NLG                          | `decide()`, `summary_of()`                                | numbers → bilingual reasons and verdict                              |

### Privacy design (important)

Your reservation price is used **only** for your utility curve, the surplus split and the "do not accept
above this" guard. It never enters the AI's decision path: the counterparty estimates your ceiling purely
from the offers you have already made, exactly like a real negotiator would.

## 6. Project layout

```
25_bargain_assistant/
  app.py                  entry point + META + seed accounts
  core/                   shared infrastructure
  domain/engine.py        model, MCTS, minimax, decisions, sessions, routes
  web/                    index.html, app.js, style.css, base.css, ui.js, vue.global.prod.js
  build.ps1               PyInstaller packaging
  README.md / README.zh-CN.md
```

## 7. HTTP API

| Method & path                               | Purpose                                                                                           |
|---------------------------------------------|---------------------------------------------------------------------------------------------------|
| `POST /api/engine/session`                  | `{role, list_price, reserve, budget, patience, condition}` → session, model, curves, plan, theory |
| `POST /api/engine/offer`                    | `{session_id, price}` → accept / counter-offer + reasons + analysis                               |
| `POST /api/engine/respond`                  | `{session_id, action:"accept"\|"reject"}` → close the deal or get the next hint                   |
| `GET /api/engine/summary?session_id=`       | deal result, utilities, surplus split, verdict                                                    |
| `GET /api/engine/history`                   | current user's finished negotiations                                                              |
| `POST /api/auth/login`, `GET /api/auth/me`  | authentication                                                                                    |
| `GET/POST/PATCH/DELETE /api/admin/users...` | user management                                                                                   |
| `GET /api/admin/audit`, `/api/admin/stats`  | audit and analytics                                                                               |
| `GET /api/health`                           | liveness probe used by the single-instance launcher                                               |

All responses are `{"ok": true, "data": ...}`; errors are `{"ok": false, "error": "..."}` with a 4xx status.

## 8. Troubleshooting

- **Window does not open**: Edge/Chrome missing → falls back to the default browser; the server keeps running,
  open <http://127.0.0.1:17855/> manually.
- **Port already used**: the launcher reuses the port if it is this app, otherwise scans the next 29 ports;
  the actual port is written to `data/logs/app.log`.
- **"No bargaining zone"**: your bottom line and the modelled counterparty reservation do not overlap.
  Change the condition, the asking price or your bottom line to create a ZOPA.
- **Accept is blocked**: the counter-offer would cross your own bottom line; the app refuses on purpose.
- **Forgot admin password**: stop the app, delete `data/app.db` (data loss) and restart — demo accounts are
  recreated.

## 9. Model notes

- Condition shifts the modelled reservation prices: `new +0.18` … `poor −0.09` relative to the asking price.
- Your patience maps to a discount factor `delta = 0.42 + 0.05 × patience` (clamped to 0.45–0.92);
  the counterparty uses `delta = 0.82`. Higher delta means more bargaining power.
- MCTS runs 180 iterations with a fixed seed, so the same state always yields the same counter-offer.
- Sessions live in the local SQLite key/value store and are keyed by a time-based session id.
