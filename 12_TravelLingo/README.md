# Travel Lingo Interpreter (TravelLingo)

> Speech in, fluent translation and speech out, fully offline.

**Course:** Introduction to Artificial Intelligence, final practice project #12  
**Domain:** travel  
**Version:** 1.0.0  
**Runs completely offline.** No internet connection is required at runtime.

## 1. What it does

An offline phrase-level speech translation demo: MFCC features + template matching recognize a curated set of travel
utterances, a phrase-table plus n-gram model translates them, and browser speech synthesis speaks the result.

## 2. Features

- Audio upload or text input
- MFCC + DTW/template ASR demo
- Chinese-English phrase translation
- Speech synthesis playback
- Scenario phrasebook (ordering, directions)
- Conversation history

Both a desktop window and a web interface are included in the same single executable. Administrators get user
management, announcements, audit logs, system health, and data export. End users get the domain workspace and a personal
profile.

## 3. Artificial intelligence methods

- **MFCC feature extraction**: MFCC converts audio into mel-frequency cepstral coefficients that summarize the spectral
  envelope. Comparing MFCC sequences with Dynamic Time Warping handles speaking-rate differences in the phrase-level
  recognizer.
- **Dynamic Time Warping / template matching**: Expectation-Maximization handles latent variables by alternating
  posterior estimation and maximum-likelihood parameter updates. It is used here for soft clustering and probabilistic
  topic grouping.
- **N-gram translation model**: A character or word n-gram language model estimates P(next | previous n-1). It is
  trained on the domain corpus and used for constrained generation and fluency scoring. Back-off to shorter contexts
  keeps generation from stalling.
- **Sequence similarity**: This method is implemented in the project's offline AI core and applied to the domain task
  described above.
- **Speech synthesis (browser)**: This method is implemented in the project's offline AI core and applied to the domain
  task described above.

Each method is implemented in `app/core/` with explanatory Chinese comments, and the domain logic that applies it lives
in `app/domain.py`. The generated `REPORT.docx` explains the formulas, the design decisions, and the evaluation for this
project.

## 4. Quick start

### Desktop mode (default)

Double-click `TravelLingo.exe`. A native window opens at `http://127.0.0.1:47123`. Closing the window does **not** stop
the backend; use the tray icon to reopen the interface or quit the process.

### Web mode (headless)

```bat
TravelLingo.exe --web
```

The server listens on `0.0.0.0:47123` and does not open a browser. Open `http://<this-machine-ip>:47123` from any device
on the same LAN.

### Run from source (development)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -r requirements.txt
.\run_dev.ps1
```

## 5. Accounts

| Role          | Username | Password   |
|---------------|----------|------------|
| Administrator | `admin`  | `admin123` |
| End user      | `demo`   | `demo123`  |

Self-registration is enabled for end users. Change the demo passwords after the first sign-in. Passwords are stored as
PBKDF2-HMAC-SHA256 hashes with per-user salts; session tokens are stored as SHA-256 digests.

## 6. Project structure

```
12_TravelLingo/
  TravelLingo.exe      final single-file executable
  main.py                  desktop/web entry point
  app/                     Flask backend, auth, offline AI core
    core/                  NumPy implementations of the algorithms
    domain.py              project-specific routes and logic
    llm.py                 offline retrieval + n-gram language model
  frontend/                Vue 3 UI (local assets, no CDN)
  models/                  trained weights loaded at runtime
  data_seed/               demo data and domain corpus
  REPORT.docx              bilingual report
  README.md                this file
  README_zh.md             Chinese README
```

## 7. Data and privacy

Runtime data is stored in `data/` next to the executable (falling back to `%LOCALAPPDATA%` when that folder is
read-only). The SQLite database contains accounts, audit logs, announcements, feedback, uploads, and domain records. No
data leaves the machine.

## 8. API overview

- `POST /api/auth/login`, `POST /api/auth/register`, `GET /api/auth/me`
- `GET /api/announcements`, `POST /api/feedback`, `POST /api/upload`
- `GET /api/admin/users`, `GET /api/admin/audit`, `GET /api/admin/stats`
- `GET /api/admin/export`, `POST /api/admin/data/clear`, `POST /api/admin/shutdown`
- Domain endpoints under `/api/domain/...`

## 9. Build the executable

```powershell
.\build.ps1
```

The script installs PyInstaller if needed, bundles `frontend/`, `models/`, `data_seed/`, and `App.ico`, and
copies `TravelLingo.exe` to the project root.

## 10. Troubleshooting

- **Port already in use:** another instance may be running. The launcher detects its own instance and opens the existing
  interface. If another program owns port 47123, close it or run `TravelLingo.exe --port 49xxx`.
- **Blank window:** check `data/logs/app.log`. The launcher falls back to an Edge app window if the embedded WebView is
  unavailable.
- **Firewall prompt:** the web interface listens on `0.0.0.0` so LAN devices can connect; allow private networks if you
  want that.
- **Reset data:** stop the app, delete `data/app.db`, and restart. Demo data and accounts are recreated.

## 11. Limitations

This is a teaching prototype. Medical, legal, and financial outputs are for demonstration only and must not replace
professional judgement. The offline language model is a compact retrieval + n-gram system, not a cloud-scale LLM; it is
designed to be explainable, fast, and fully offline.
