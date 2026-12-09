# Smart Home Brain — AI Introduction Final Practice (Project 22)

An offline central-control brain for a smart home: one sentence in natural language becomes a set of
validated device transitions. A Naive Bayes intent model and regex/dictionary slot filling parse the
sentence, a finite state machine guards every device change, and a rule engine handles time /
temperature / humidity automations.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), pure-Python AI algorithms (no scikit-learn, no network).
- **Frontend**: Vue 3 (local `vue.global.prod.js`), hand-written SVG charts, bilingual EN/ZH.
- **Desktop + Web in one binary**: the packaged EXE starts the HTTP server on `0.0.0.0:17852` and opens
  a chromeless Edge/Chrome app window. Closing the window does **not** stop the backend.

## 1. Demo accounts

| Role  | Username  | Password       |
|-------|-----------|----------------|
| Admin | `admin`   | `Admin@2026`   |
| User  | `student` | `Student@2026` |

Administrators can create, disable, reset and delete accounts (the last active admin is protected),
and can manage the device catalogue.

## 2. Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only (no window)
```

Open <http://127.0.0.1:17852/> locally, or `http://<LAN-IP>:17852/` from another device.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\SmartHome.exe` (~12–18 MB). Runtime data lives next to the EXE
(`data/app.db`, `data/logs/app.log`, `data/browser_profile/`).

## 4. Features

### Central control

- Command bar with eight quick phrases, e.g. *I want to watch a movie*, *I feel a bit cold*,
  *dim the living room light*, *turn off the AC in 30 minutes*, *open the bedroom curtain*.
- Parse card: intent + confidence, intent probability bars, four slot boxes (device / action / value /
  time), corrections applied by the rule layer, and every device transition (from → to).
- Four scenes: movie night, sleep, coming home, leaving home — each pushes several devices at once.
- Nine devices in two rooms (living room: light, AC, curtain, TV, speaker; bedroom: light, AC,
  curtain, humidifier) with power switch, slider and ± buttons. The panel controls go through the
  same state machine as the language commands.
- Besides the command there are scheduled tasks ("in 30 minutes…") — the backend applies them as soon
  as their time has passed.
- Simulated sensors (temperature / humidity / time) drive the rule engine; every refresh evaluates them.

### Automations

- Four seeded rules: above 28 °C → AC 25 °C; humidity below 35% → humidifier level 3;
  after 23:00 → living room light off; from 07:00 → living room curtain open.
- Rule cards show the IF/THEN form, a live "condition true/false" badge for the current sensor values,
  and the deletion control.
- Inline rule builder: trigger type, operator, threshold, target device, action, action value.
- "Evaluate now" runs the whole rule set and really applies the actions to the device state.

### Energy

- Daily kWh, cost and price, per-device share bars and bar chart, 24-hour profile line chart,
  last-seven-days bar chart. Estimated from rated wattage × a fixed hourly usage profile that depends
  on the current device state (clearly labelled as demo data).

### History, settings and administration

- History of every command with intent, slot summary and the number of device changes; delete any record.
- Password change, feedback, dark/light theme, EN/ZH switch.
- Admin: device management (rename, rated wattage — immediately affects the energy estimate),
  user management, audit log with CSV export, analytics dashboard.

## 5. How AI is applied (course requirement mapping)

| Method                            | Where                                                                       | Input → Output                                            |
|-----------------------------------|-----------------------------------------------------------------------------|-----------------------------------------------------------|
| Naive Bayes intent classification | `TRAINING`, `NB_MODEL`, `intent_probs()`, `parse_command()`                 | sentence → 8-class probability distribution               |
| Slot filling (regex + dictionary) | `extract_slots()`                                                           | sentence → device / value / minutes / clock time / scene  |
| Rule-based correction             | `parse_command()` (`time_slot`, `query_word`, `dimmer_override`, `feeling`) | model output + slots → final intent                       |
| Finite state machine              | `DEFAULT_STATE`, `transition()`, `describe_state()`                         | (device, action, value) → new state or a rejection reason |
| Rule engine                       | `SEED_AUTOMATIONS`, `evaluate_rules()`, `_compare()`                        | sensors + rules → fired rules and device changes          |
| Scene orchestration               | `SCENES`, `apply_scene()`                                                   | scene id → multi-device target state                      |
| Energy estimation                 | `HOURLY_PROFILE`, `energy_report()`                                         | device states → hourly kWh, share, weekly trend           |

Everything runs locally: no LLM API call, no telemetry, no internet dependency.

## 6. HTTP API (selected)

| Method & path                                          | Purpose                                                         |
|--------------------------------------------------------|-----------------------------------------------------------------|
| `POST /api/auth/login`                                 | `{username,password}` → `{token,user}`                          |
| `GET /api/engine/devices?temperature=&humidity=&time=` | rooms + devices, pending tasks, rule evaluation                 |
| `POST /api/engine/command`                             | `{text,temperature,humidity,time}` → intent, slots, transitions |
| `POST /api/engine/device`                              | `{device_id,action,value}` → direct state-machine control       |
| `PATCH /api/engine/devices/<id>`                       | admin: rename device or change wattage                          |
| `POST /api/engine/scene`                               | `{scene}` → multi-device changes                                |
| `GET /api/engine/automations`                          | rules + condition preview                                       |
| `POST /api/engine/automations`                         | create a rule                                                   |
| `DELETE /api/engine/automations/<id>`                  | delete a rule                                                   |
| `POST /api/engine/automations/evaluate`                | evaluate and apply rules for given sensors                      |
| `GET /api/engine/energy`                               | kWh, cost, per-device, hourly, weekly                           |
| `GET /api/engine/history`                              | command history of this account                                 |
| `GET/POST/PATCH/DELETE /api/admin/users...`            | administrator user management                                   |
| `GET /api/admin/audit`, `/api/admin/stats`             | audit log and analytics                                         |
| `GET /api/health`                                      | liveness probe used by the single-instance launcher             |

## 7. Project layout

```
22_smart_home/
  app.py                  entry point + metadata + seed accounts
  core/                   shared infrastructure
  domain/engine.py        NLU, state machines, scenes, rule engine, energy, routes
  web/                    index.html, app.js, style.css, base.css, ui.js, vue.global.prod.js
  build.ps1               packaging
  README.md / README.zh-CN.md
```

## 8. Troubleshooting

- **No window**: Edge/Chrome missing → falls back to the default browser; open `http://127.0.0.1:17852/`.
- **Port busy**: the launcher reuses the port when it is this app, otherwise scans the next 29 ports
  (see `data/logs/app.log`).
- **A command does nothing**: read the parse card — the slot box usually shows which part was not
  recognised; try including the device name ("living room light").
- **Forgot admin password**: stop the app, delete `data/app.db` (data loss) and restart.

## 9. Notes on the data

There is no real hardware. Device states are stored in SQLite, sensors are values you type in, and
the energy numbers are estimates from rated wattage and a fixed usage profile — the interesting part
is the pipeline: sentence → slots → state machine → rule evaluation → explainable result.
