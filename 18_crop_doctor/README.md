# Crop Doctor — AI Introduction Final Practice (Project 18)

An offline leaf-disease expert: the browser extracts 20 colour/texture features, a one-vs-rest linear
SVM and a KNN vote return the Top-3 diagnoses, and the app prescribes a three-stage, biology-first
treatment plan. No image ever leaves the machine and no network API is called.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), pure-Python SVM / KNN / PCA.
- **Frontend**: Vue 3 (local `vue.global.prod.js`), Canvas 2D feature extraction, hand-written SVG charts.
- **Desktop + Web in one binary**: the EXE serves `0.0.0.0:17848` and opens a chromeless Edge app window.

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

Open <http://127.0.0.1:17848/>.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\CropDoctor.exe`. Runtime data goes to `data/` next to the EXE (or `%LOCALAPPDATA%`).

## 4. Features

### Diagnosis

- Upload a JPG/PNG or pick one of five built-in leaf samples.
- The canvas pipeline resizes the image to 256×256 and extracts 20 features: mean/spread of R,G,B,
  HSV means, green/yellow/brown ratios, excess-green index, edge density, edge strength, Laplacian
  energy, grey entropy, contrast, homogeneity and lesion ratio.
- One-vs-rest linear SVM (5 binary classifiers) and distance-weighted KNN (k = 7) are fused
  60/40 into the final probability.
- Top-3 confidence bars, severity badge and per-feature signals (z-scores) explain the decision.
- PCA scatter shows all 200 training samples plus the query leaf on the first two components.
- Treatment is split into **Act now / Next 7 days / Prevention**, with biological control first and
  chemical fungicides only as a last resort.

### Knowledge base

- Five classes: healthy, rice blast, powdery mildew, leaf spot, rust.
- Every class stores pathogen, symptoms, cause, expected loss and the three treatment stages.
- Administrators can edit the three stages (EN + ZH) in the “Knowledge base” page; edits are stored in
  SQLite and take effect immediately.

### Account features

- Diagnosis history with “view” (re-runs the stored features) and delete.
- Password change, light/dark theme, EN/ZH switch, feedback.
- Administrator console: user CRUD, disable, reset, audit log with CSV export, analytics.

## 5. How AI is applied (course requirement mapping)

| Method                                   | Code location                                               | Input → Output                                             |
|------------------------------------------|-------------------------------------------------------------|------------------------------------------------------------|
| 20-d colour + texture feature extraction | `web/app.js` → `extractFeatures()`                          | canvas pixels → 20 numbers in [0,1]                        |
| One-vs-rest linear SVM                   | `domain/engine.py` → `SVM_MODELS`, `svm_fit`, `svm_predict` | standardised features → 5 decision scores                  |
| KNN voting                               | `_knn_distribution()`                                       | standardised features → class probabilities + 7 neighbours |
| Probability fusion                       | `diagnose()`                                                | SVM probs, KNN probs → Top-3 confidences                   |
| PCA                                      | `pca_fit` + `PCA_POINTS`                                    | 200×20 matrix → 2-D projection, explained variance         |
| Expert system                            | `KNOWLEDGE`, `knowledge_list()`                             | class id → three-stage bilingual treatment plan            |

Training data is generated at start-up from five prototypes with a fixed random seed (±0.035 Gaussian
jitter, 40 samples per class), so results are reproducible and no dataset download is needed.

## 6. Project layout

```
18_crop_doctor/
  app.py                  entry point + metadata + seed accounts
  core/                   shared infrastructure
  domain/engine.py        features, SVM/KNN/PCA, knowledge base, routes
  web/                    index.html, app.js, style.css, base.css, ui.js, vue.global.prod.js
  build.ps1 / App.ico     packaging
  README.md / README.zh-CN.md
```

## 7. HTTP API (selected)

| Method & path                               | Purpose                                              |
|---------------------------------------------|------------------------------------------------------|
| `GET /api/engine/features`                  | 20 feature definitions, 5 prototypes, 200 PCA points |
| `GET /api/engine/diseases`                  | disease knowledge base                               |
| `PATCH /api/engine/diseases/<id>`           | administrator edits the three treatment stages       |
| `POST /api/engine/diagnose`                 | `{features:[20]}` → Top-3, SVM/KNN detail, PCA, plan |
| `GET /api/engine/history`                   | saved diagnoses for the current account              |
| `GET /api/engine/history/<id>`              | re-diagnose a stored feature vector                  |
| `GET/POST/PATCH/DELETE /api/admin/users...` | administrator user management                        |
| `GET /api/admin/audit`, `/api/admin/stats`  | audit trail and analytics                            |
| `GET /api/health`                           | liveness probe                                       |

## 8. Troubleshooting

- **Window does not open**: Edge/Chrome missing → falls back to the default browser; open the URL manually.
- **Port already used**: the launcher reuses the port when it is this app, otherwise scans the next 29 ports.
- **Upload rejected**: only image MIME types are accepted; very large photos are downscaled in canvas.
- **Diagnosis looks wrong on a real photo**: the model is trained on five synthetic prototypes for
  teaching; background clutter changes colour statistics. Crop the leaf tightly before uploading.
- **Antivirus flags the EXE**: PyInstaller binaries are unsigned; add an exclusion.
- **Forgot admin password**: stop the app, delete `data/app.db` and restart (data loss).
