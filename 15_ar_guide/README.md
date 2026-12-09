# AR Heritage Guide — AI Introduction Final Practice (Project 15)

An offline, bilingual "point-and-listen" guide for five Hangzhou landmarks. A photo (or one of the
built-in canvas drawings) is turned into colour/edge features **in the browser**, classified on the
server with a convolution demo plus weighted KNN, and answered with an AR-style overlay, a story,
a poem and spoken narration.

- **Backend**: Python 3.11+ / Flask, pure-Python CNN building blocks and KNN (no TensorFlow, no network).
- **Frontend**: Vue 3 (local build), Canvas 2D feature extraction, hand-written SVG charts, EN + 中文.
- **Desktop + Web in one binary**: the EXE binds `0.0.0.0:17845` and opens a chromeless Edge/Chrome
  window; closing the window leaves the server running.

## 1. Demo accounts

| Role  | Username  | Password       |
|-------|-----------|----------------|
| Admin | `admin`   | `Admin@2026`   |
| User  | `student` | `Student@2026` |

Registration is open on the sign-in screen. Administrators can create, disable, reset and delete
accounts; the last active administrator is protected.

## 2. Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only
```

Open <http://127.0.0.1:17845/>.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\ARGuide.exe`. Runtime data (`data/app.db`, logs, browser profile) is created next to the
EXE, or under `%LOCALAPPDATA%\AI101FinalPractice\ai101_15_ar_guide\` if the folder is read-only.

## 4. Features

### AR recognition

- Five built-in examples are **drawn on canvas** from each landmark's palette and texture — no image
  files, no downloads; colour tone and silhouette differ per landmark.
- Upload any JPG/PNG: it is drawn into the same 320×320 canvas and processed locally (never uploaded).
- In-browser extraction: 24-bin RGB histogram, brightness, edge density, dominant colour and a
  16×16 grayscale thumbnail.
- Server-side classification: three 3×3 kernels (`vertical`, `horizontal`, `blob`) → `conv2d` →
  2×2 `max_pool2d` → 7×7 maps (rendered as a heat map), plus weighted KNN over 30 gallery templates
  and histogram cosine similarity. Confidence = 65 % KNN vote share + 35 % cosine.
- Two rejection rules instead of guessing: confidence floor (45 %) and palette-gap limit
  (dominant colour must be within 120 RGB units of some landmark signature).
- AR overlay card (glass panel with era, name, location and the first poem line), scanning line
  animation, per-recognition latency.

### Landmark atlas

- Story, poem with author, three anecdotes and a narration script per landmark, bilingual.
- Text-to-speech via `speechSynthesis` (module-wide read button, per-dialog read button).

### History, settings, administration

- Recognition history with confidence and low-confidence flags, deletable per row.
- Password change, language/theme switch, feedback.
- Admin console: user CRUD, audit log + CSV export, analytics with action-distribution chart.

## 5. How AI is applied (course requirement mapping)

| Method                    | Where                                                                | Input → output                                                                           |
|---------------------------|----------------------------------------------------------------------|------------------------------------------------------------------------------------------|
| Image feature engineering | `web/vision.js` → `Vision.extract()`                                 | canvas pixels → 24-bin histogram, brightness, edge density, dominant colour, 16×16 thumb |
| Convolution (conv2d)      | `_conv_features()` in `domain/engine.py` using `core.mini_ai.conv2d` | 16×16 thumb + 3 kernels → 14×14 feature maps                                             |
| Max pooling               | `_conv_features()` using `core.mini_ai.max_pool2d`                   | 14×14 maps → 7×7 maps (shown in the UI)                                                  |
| KNN classification        | `_build_gallery()` + `core.mini_ai.knn_predict`                      | 35-dim vector → landmark + weighted neighbours                                           |
| Cosine similarity         | `core.ai_logic.cosine` inside `recognize()`                          | histogram vs gallery histograms → similarity evidence                                    |
| Rejection / calibration   | `CONFIDENCE_FLOOR`, `PALETTE_GAP_LIMIT`                              | score + colour distance → accept or refuse                                               |

All computation is local: no model download, no cloud vision API, no telemetry.

## 6. Project layout

```
15_ar_guide/
  app.py                  entry point, META, seed accounts
  core/                   shared infrastructure (store, server factory, launcher, mini_ai, ai_logic)
  domain/engine.py        landmark knowledge base, gallery, conv/pool demo, KNN, Flask blueprint `bp`
  web/vision.js           canvas drawing + feature extraction (used by the UI)
  web/app.js              Vue 3 single-page UI
  web/style.css           viewfinder / AR overlay / heat-map styles
  build.ps1               PyInstaller packaging
  README.md / README.zh-CN.md
```

## 7. HTTP API

| Method & path                                                      | Purpose                                                                                  |
|--------------------------------------------------------------------|------------------------------------------------------------------------------------------|
| `POST /api/auth/login`                                             | `{username,password}` → `{token,user}`                                                   |
| `GET /api/engine/landmarks`                                        | five landmarks with palette/texture (used to draw the examples)                          |
| `GET /api/engine/landmarks/<id>`                                   | story, poem, anecdotes, narration                                                        |
| `POST /api/engine/recognize`                                       | `{histogram, brightness, edge_density, dominant, thumb}` → top-3, conv maps, explanation |
| `GET /api/engine/history`                                          | recognition records of the current user                                                  |
| `GET /api/engine/summary`                                          | counters for the header cards                                                            |
| `GET/POST/PATCH/DELETE /api/admin/users...`                        | administrator user management                                                            |
| `GET /api/admin/audit`, `/api/admin/audit.csv`, `/api/admin/stats` | audit and analytics                                                                      |
| `GET /api/health`                                                  | liveness probe used by the single-instance launcher                                      |

## 8. Troubleshooting

- **"Not recognised" for a real photo**: the matcher is tuned on colour signatures; a grey-sky
  snapshot far from every palette is rejected on purpose. Use one of the built-in examples to see
  the happy path, or a photo dominated by the landmark itself.
- **No voice**: `speechSynthesis` needs a system `en-US`/`zh-CN` voice; text is always available.
- **Port already in use**: the launcher reuses the port when it is this app, otherwise scans the next
  29 ports and logs the actual one.
- **Window does not open**: Edge/Chrome missing → falls back to the default browser; the server keeps
  running on port 17845.
- **Antivirus flags the EXE**: add an exclusion; the binary is unsigned but only bundles Python,
  Flask and this project.

## 9. Design notes

- Gallery templates are generated deterministically (fixed seeds) from each palette under six lighting
  levels, so the classifier tolerates a brighter or darker capture of the same building. This was
  verified end-to-end with real canvas captures: 5/5 self-made samples are recognised with
  78–98 % confidence.
- Feature blocks are normalised **separately** and then weighted (histogram 1.0, dominant colour 1.0,
  brightness/edge/conv 0.2). Normalising all 35 numbers at once let the convolution block dominate
  and pushed predictions towards the flattest class — the bug and its fix are documented in
  `_build_vector()`.
