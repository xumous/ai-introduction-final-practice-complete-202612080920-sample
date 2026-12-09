# Introduction to Artificial Intelligence — Final Practice (30 Applications)

Thirty self-contained, **offline** AI applications built for the course *Introduction to Artificial
Intelligence*. Every application is a full-stack product: Python/Flask backend, Vue 3 frontend,
SQLite persistence, role-based access (student + administrator), bilingual UI (English default /
中文), and a **single-file Windows executable** that embeds Python, Flask, the AI models and the UI.

No application calls the internet at runtime. All data is embedded or deterministically generated,
and all algorithms are implemented in pure Python inside each project's `core/` folder.

## 1. Common demo accounts

| Role          | Username  | Password       |
|---------------|-----------|----------------|
| Administrator | `admin`   | `Admin@2026`   |
| Student       | `student` | `Student@2026` |

Every app also supports self-registration (role `user`). Administrators can create, disable, reset
and delete accounts; the last active administrator is protected.

## 2. How each application runs

A packaged app is one file, e.g. `02_paper_reader/dist/PaperReader.exe`.

- Double-click the EXE → a chromeless desktop window opens (Edge/Chrome `--app` mode) **and** the
  HTTP server listens on `0.0.0.0:<project port>`.
- Closing the window does **not** stop the backend (by design).
- The web edition is reachable from another device at `http://<LAN-IP>:<port>/`.
- Runtime data lives in `data/` next to the EXE (`app.db`, `logs/`, `browser_profile/`). If that
  folder is read-only, it falls back to `%LOCALAPPDATA%\AI101FinalPractice\<app_id>\`.
- Launching the same EXE twice reuses the running instance (single-instance guard), so no port
  conflicts and no duplicate backends.

Run from source instead:

```powershell
cd 02_paper_reader
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only (no window)
```

Rebuild the EXE:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

## 3. Project catalogue

| #  | Folder                  | Application                                                                   | Port  | Core AI methods                                                                    |
|----|-------------------------|-------------------------------------------------------------------------------|-------|------------------------------------------------------------------------------------|
| 01 | `01_code_tutor`         | Code Tutor Agent — diagnoses tracebacks and teaches without revealing answers | 17831 | Predicate rules, AST analysis, Naive Bayes, logistic regression, knowledge tracing |
| 02 | `02_paper_reader`       | Paper Reading Assistant — summaries, mind map, cited Q&A                      | 17832 | TF-IDF, LSA, TextRank, BM25                                                        |
| 03 | `03_exercise_generator` | Personalized Exercise Generator — IRT-driven adaptive practice                | 17833 | IRT, knowledge tracing, SM-2, template generation                                  |
| 04 | `04_civic_miner`        | Civic Value Miner — history NER, timeline, teaching cases                     | 17834 | Rule NER, TF-IDF, K-means, TextRank                                                |
| 05 | `05_report_grader`      | Lab Report Grader — rubric + code-aware feedback                              | 17835 | AST analysis, decision tree, regression calibration                                |
| 06 | `06_medical_report`     | Medical Report Interpreter — plain-language lab explanations                  | 17836 | Medical NER, logistic regression, decision tree, guardrails                        |
| 07 | `07_tcm_prescription`   | TCM Prescription Checker — formula recommendation + incompatibility proof     | 17837 | Knowledge graph, Horn clauses, TF-IDF                                              |
| 08 | `08_mind_companion`     | Mind Companion — empathetic dialogue with risk detection                      | 17838 | Sentiment lexicon, Naive Bayes, dialogue state machine                             |
| 09 | `09_triage`             | Smart Triage — department routing + queue-based wait estimate                 | 17839 | Naive Bayes, decision tree, M/M/c queueing                                         |
| 10 | `10_rare_disease`       | Rare Disease Assistant — Bayesian differential diagnosis                      | 17840 | Bayesian inference, knowledge graph, cosine similarity                             |
| 11 | `11_hangzhou_planner`   | Hangzhou Trip Planner — crowd-aware itinerary optimization                    | 17841 | A*, TSP 2-opt, regression                                                          |
| 12 | `12_travel_translator`  | Travel Translator — zh/en/ja/ko conversation                                  | 17842 | Phrase MT, language ID, attention alignment                                        |
| 13 | `13_traffic_forecast`   | Traffic Forecast — next-hour congestion and diversion                         | 17843 | Autoregression, Dijkstra, z-score                                                  |
| 14 | `14_access_nav`         | Accessible Navigation — step-free routing and voice guidance                  | 17844 | Constrained A*, obstacle rules                                                     |
| 15 | `15_ar_guide`           | AR Heritage Guide — landmark recognition and narration                        | 17845 | Colour/edge features, CNN demo, k-NN                                               |
| 16 | `16_fraud_detection`    | Fraud Detection — anomaly scoring and investigation reports                   | 17846 | Logistic regression, z-score, rules, K-means                                       |
| 17 | `17_robo_advisor`       | Robo Advisor — risk-profiled portfolios and efficient frontier                | 17847 | Mean-variance optimization, PCA, sentiment                                         |
| 18 | `18_crop_doctor`        | Crop Doctor — leaf disease diagnosis and organic treatment                    | 17848 | Image features, SVM (OvR), k-NN, PCA                                               |
| 19 | `19_agri_price`         | Agri Price Forecast — 7-day prices with intervals                             | 17849 | Regression, autoregression, interval estimation                                    |
| 20 | `20_livestream_script`  | Livestream Script Studio — adaptive sales scripts                             | 17850 | Template NLG, sentiment, ε-greedy bandit                                           |
| 21 | `21_elder_care`         | Elder Care Companion — reminders, chat, SOS                                   | 17851 | Dialect mapping, Naive Bayes, scheduling                                           |
| 22 | `22_smart_home`         | Smart Home Brain — natural-language device control                            | 17852 | Slot filling, Naive Bayes, state machine, rules                                    |
| 23 | `23_legal_aid`          | Legal Aid Assistant — statutes, steps and evidence                            | 17853 | Naive Bayes, BM25, rule reasoning                                                  |
| 24 | `24_resume_screener`    | Resume Screener & Interviewer — ranking + mock interview                      | 17854 | TF-IDF, cosine, rubric scoring, NLG                                                |
| 25 | `25_bargain_assistant`  | Bargain Assistant — game-theoretic negotiation                                | 17855 | Rubinstein bargaining, MCTS, utility models                                        |
| 26 | `26_rl_scheduler`       | RL Delivery Scheduler — Q-learning route discovery                            | 17856 | Q-learning, ε-greedy, Dijkstra                                                     |
| 27 | `27_opinion_dashboard`  | Opinion Radar — sentiment, topics and briefs                                  | 17857 | Sentiment, K-means, PCA, PageRank                                                  |
| 28 | `28_debate_partner`     | AI Debate Partner — argument building and attack simulation                   | 17858 | Argument graph, minimax, fallacy rules                                             |
| 29 | `29_rag_qa`             | Document RAG Assistant — cited answers or honest refusal                      | 17859 | Chunking, BM25, LSA, extractive QA                                                 |
| 30 | `30_prompt_engineer`    | Prompt Engineer — clarification dialogue and prompt synthesis                 | 17860 | Slot filling, weighted rubric, template synthesis                                  |

## 4. Shared architecture

```
<project>/
  app.py                 metadata, seed accounts, application assembly
  core/
    store.py             SQLite: users, sessions, audit, records, key-value settings
    server.py            Flask factory: auth, admin API, static hosting, SPA fallback
    launcher.py          single-instance guard, threaded server, desktop window
    mini_ai.py           regression, trees, NB, k-NN, k-means, PCA, LDA, AdaBoost, SVM,
                         GMM/EM, MLP with backprop, convolution/pooling, residual, attention
    ai_logic.py          TF-IDF/BM25/LSA/TextRank, sentiment, A*, Dijkstra, TSP,
                         minimax/alpha-beta, MCTS, Nash, Rubinstein, unification/Horn
                         clauses, knowledge graph, causality, AR forecasting, Q-learning
  domain/engine.py       project-specific algorithms and REST endpoints
  web/                   index.html, app.js, style.css, base.css, ui.js, vue.global.prod.js
  dist/<Name>.exe        single-file deliverable
  README.md / README.zh-CN.md
```

All apps share one design system (`web/base.css`) and one UI utility layer (`web/ui.js`: API client,
toasts, modals, SVG charts). Each app adds its own pages, workflows and visual accent.

## 5. Security and data

- Passwords: PBKDF2-HMAC-SHA256, 120,000 iterations, per-user random salt.
- Sessions: cryptographically random tokens, 7-day expiry, revoked on password reset/disable.
- Login throttling: 8 failures per IP per minute.
- Audit log: every login, analysis and administrative action, exportable as CSV.
- SQLite access is serialised with a re-entrant lock; all SQL is parameterised.
- No telemetry, no external network requests, no third-party analytics.

## 6. Verification

Each project can be validated end-to-end:

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File _shared\verify.ps1 `
  -Dir 02_paper_reader -ExeName PaperReader -Port 17832 -Project 02
```

The script checks JS/Python syntax, starts the source server, runs the API smoke test, verifies the
Vue app mounts in a headless browser, runs the packaged EXE, verifies single-instance behaviour and
renders again. All projects in this repository are expected to finish with `verification complete`.

## 7. Academic notes

The assignments require applying the AI methods listed in the syllabus. Each project's
`README.md` contains a “How AI is applied” table mapping method → code location → input/output.
All datasets are synthetic or public-domain-style summaries written for teaching; medical, legal,
financial and psychological applications display explicit non-professional-advice disclaimers.
