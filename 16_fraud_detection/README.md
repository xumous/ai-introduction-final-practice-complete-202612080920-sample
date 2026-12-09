# Fraud Detection Agent — AI Introduction Final Practice (Project 16)

A bilingual, offline fraud-monitoring console. 120 deterministic synthetic transactions are scored by a
transparent logistic regression, a z-score test and six hard business rules; the highest-risk payments
land in an investigator queue with a one-click, bilingual investigation report.

- **Backend**: Python 3.11+ / Flask, pure-Python ML (`core/mini_ai.py`, `core/ai_logic.py`), SQLite via the shared
  store.
- **Frontend**: Vue 3 (local build), hand-written SVG charts, English default + 中文.
- **Desktop + Web in one binary**: the EXE binds `0.0.0.0:17846` and opens a chromeless Edge/Chrome
  window; closing the window keeps the server running.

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

Open <http://127.0.0.1:17846/>.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\FraudDetection.exe`. Runtime data (`data/app.db`, logs, browser profile) is written next
to the EXE, or under `%LOCALAPPDATA%\AI101FinalPractice\ai101_16_fraud_detection\` when the folder is
read-only.

## 4. Features

### Alert queue (landing page)

- KPI cards: transactions, high-risk count, total amount, average risk, open alerts, z-score outliers.
- Priority queue of every transaction above 0.60 risk with status flow
  `open → investigating → closed` (persisted in the app KV store) and investigator notes.
- Amount-vs-hour scatter with per-level colours, so night-time clusters are visible at a glance.

### Transaction ledger

- Full 120-row ledger with risk score, level, z-score, rule count and cluster id.
- Filters: free-text (id / category), risk level, merchant category; Enter submits.
- Detail dialog: model probability, rule score, z-score, **feature contributions** (weight × value,
  red = pushes risk up, green = pushes it down), each triggered rule with its numeric evidence and
  the behavioural cluster this payment resembles.

### Investigation report

- `Generate report` produces a bilingual report (conclusion → evidence → cluster → recommended action
  → data notes) that can be copied or downloaded as `fraud-report-<id>.txt`.

### Analytics

- Logistic-regression weights, bias, accuracy / precision / recall / F1, confusion-matrix heat map.
- Risk distribution, merchant-category volumes, K-Means cluster profiles (size, average amount,
  night share, fraud share), silhouette score and alert status distribution.

### History, settings, administration

- History of detections and reports with delete.
- Password change, language/theme, feedback.
- Admin console: user CRUD, audit log + CSV export, system analytics.

## 5. How AI is applied (course requirement mapping)

| Method                    | Where                                                        | Input → output                                                                                                                  |
|---------------------------|--------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------|
| Logistic regression       | `MODEL` in `domain/engine.py` (`logistic_regression_fit`)    | 7 features → probability of fraud; weights shown in the UI                                                                      |
| Feature engineering       | `FEATURES` list with `fn` lambdas                            | raw transaction → scaled/intuitive signals (amount, night, distance, device freshness, failures, category risk, hour deviation) |
| Z-score anomaly detection | `AMOUNT_Z`, `zscore_anomalies()` from `core/ai_logic.py`     | amount series → per-transaction z and an outlier set                                                                            |
| Rule engine               | `RULES` list + `_rules_for()`                                | transaction → rule hits with weight and bilingual evidence                                                                      |
| K-Means clustering        | `CLUSTER_MODEL` (`kmeans_fit`, k = 4) + `_cluster_profile()` | 4-D behaviour vector → cluster id, centroid profile, silhouette                                                                 |
| Evaluation                | `accuracy`, `precision_recall_f1`, `confusion_matrix`        | predictions vs labels → metrics and confusion matrix                                                                            |
| Explainability            | `DETECTIONS[i]["contributions"]`                             | weight × value decomposition → per-feature contribution bars                                                                    |

Data is synthetic and deterministic (`random.Random(42)`), with deliberate overlap: six "suspicious but
legitimate" payments and two fraudulent payments that mimic normal behaviour. That keeps the metrics
honest (≈0.98 accuracy, recall 0.80) instead of a suspicious 100 %.

## 6. Project layout

```
16_fraud_detection/
  app.py                  entry point, META, seed accounts
  core/                   shared infrastructure (store, server factory, launcher, mini_ai, ai_logic)
  domain/engine.py        data synthesis, model training, rules, clustering, reports, Flask blueprint `bp`
  web/app.js              Vue 3 single-page UI
  web/style.css           console / contribution bars / report styles
  build.ps1               PyInstaller packaging
  README.md / README.zh-CN.md
```

## 7. HTTP API

| Method & path                                                      | Purpose                                                             |
|--------------------------------------------------------------------|---------------------------------------------------------------------|
| `POST /api/auth/login`                                             | `{username,password}` → `{token,user}`                              |
| `GET /api/engine/transactions?q=&level=&category=&limit=`          | ledger with risk annotations                                        |
| `GET /api/engine/alerts`                                           | queue items + status counts                                         |
| `PATCH /api/engine/alerts/<id>`                                    | `{status,note}` → updated alert                                     |
| `POST /api/engine/detect`                                          | `{transaction_id}` → full detection, contributions, cluster, alert  |
| `POST /api/engine/report`                                          | `{transaction_id}` → bilingual investigation report                 |
| `GET /api/engine/stats`                                            | KPI, model metrics, weights, scatter, buckets, clusters, categories |
| `GET /api/engine/history`                                          | detections and reports of the current user                          |
| `GET/POST/PATCH/DELETE /api/admin/users...`                        | administrator user management                                       |
| `GET /api/admin/audit`, `/api/admin/audit.csv`, `/api/admin/stats` | audit and analytics                                                 |
| `GET /api/health`                                                  | liveness probe used by the single-instance launcher                 |

## 8. Troubleshooting

- **Port already in use**: the launcher reuses the port when it is this app, otherwise scans the next
  29 ports and logs the actual one in `data/logs/app.log`.
- **Window does not open**: Edge/Chrome missing → falls back to the default browser; the server keeps
  running on port 17846.
- **Alert statuses look reset**: statuses are persisted per installation in `data/app.db` (KV table);
  deleting the database restores the initial queue.
- **Antivirus flags the EXE**: add an exclusion; the binary is unsigned but only bundles Python,
  Flask and this project.
- **Numbers differ from the README**: everything is seeded, but editing `_synthesize_transactions()`
  changes the dataset — re-check `GET /api/engine/stats` after such a change.

## 9. Design notes

- Risk = `0.5 × model + 0.2 × normalized |z| + 0.3 × rule score`. Three weak signals that agree beat
  one strong signal that can be gamed; the weights are visible in the UI so the fusion is auditable.
- The z-score component uses `(|z| − 1) / 2.5` so that only genuinely unusual amounts contribute, and
  large amounts do not saturate the score.
- Reports intentionally state the model's own limitations (recall 0.80) instead of claiming perfection.
