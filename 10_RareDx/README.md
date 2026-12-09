# Rare Disease Assistant (RareDx)

> Connects atypical symptoms to rare-disease hypotheses with evidence.

**Course:** Introduction to Artificial Intelligence, final practice project #10  
**Domain:** medical  
**Version:** 1.0.0  
**Runs completely offline.** No internet connection is required at runtime.

## 1. What it does

Enter atypical symptoms; a rare-disease knowledge graph retrieves candidates, Bayesian inference ranks hypotheses, and a
predicate-logic rule layer explains supporting and conflicting evidence.

## 2. Features

- Symptom ontology and HPO-style terms
- Candidate disease ranking
- Bayesian differential diagnosis
- Evidence for/against each hypothesis
- Similar case retrieval
- Clinician note export

Both a desktop window and a web interface are included in the same single executable. Administrators get user
management, announcements, audit logs, system health, and data export. End users get the domain workspace and a personal
profile.

## 3. Artificial intelligence methods

- **Bayesian Network inference**: A Bayesian network encodes conditional dependencies in a DAG. Exact inference
  enumerates hidden variables and weights each full assignment by its joint probability, then normalizes to obtain the
  posterior.
- **EM / GMM for phenotype clustering**: A Gaussian mixture models the data as a weighted sum of Gaussians.
  Expectation-Maximization alternates responsibility computation (E-step) and parameter updates (M-step), increasing the
  likelihood each round.
- **Knowledge Graph retrieval**: Entities become nodes and relations become weighted directed edges. Retrieval is graph
  traversal plus shortest-path search, and rule-based inference derives new facts. This gives the application a
  traceable evidence chain instead of a black-box answer.
- **Predicate logic rules**: Expert rules encode hard constraints that must never be violated (for example
  incompatibility checks or emergency red flags). Rules run before statistical models and can veto unsafe outputs, which
  is essential for medical and legal scenarios.
- **LSA similarity**: Latent Semantic Analysis applies truncated SVD to the term-document matrix, projecting terms and
  documents into a low-dimensional semantic space where synonyms and related concepts become close.

Each method is implemented in `app/core/` with explanatory Chinese comments, and the domain logic that applies it lives
in `app/domain.py`. The generated `REPORT.docx` explains the formulas, the design decisions, and the evaluation for this
project.

## 4. Quick start

### Desktop mode (default)

Double-click `RareDx.exe`. A native window opens at `http://127.0.0.1:47119`. Closing the window does **not** stop the
backend; use the tray icon to reopen the interface or quit the process.

### Web mode (headless)

```bat
RareDx.exe --web
```

The server listens on `0.0.0.0:47119` and does not open a browser. Open `http://<this-machine-ip>:47119` from any device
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
10_RareDx/
  RareDx.exe      final single-file executable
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
copies `RareDx.exe` to the project root.

## 10. Troubleshooting

- **Port already in use:** another instance may be running. The launcher detects its own instance and opens the existing
  interface. If another program owns port 47119, close it or run `RareDx.exe --port 49xxx`.
- **Blank window:** check `data/logs/app.log`. The launcher falls back to an Edge app window if the embedded WebView is
  unavailable.
- **Firewall prompt:** the web interface listens on `0.0.0.0` so LAN devices can connect; allow private networks if you
  want that.
- **Reset data:** stop the app, delete `data/app.db`, and restart. Demo data and accounts are recreated.

## 11. Limitations

This is a teaching prototype. Medical, legal, and financial outputs are for demonstration only and must not replace
professional judgement. The offline language model is a compact retrieval + n-gram system, not a cloud-scale LLM; it is
designed to be explainable, fast, and fully offline.
