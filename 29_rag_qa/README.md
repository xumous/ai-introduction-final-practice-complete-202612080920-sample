# Document RAG Assistant — AI Introduction Final Practice (Project 29)

An offline retrieval-augmented question answering app. It answers **only** from the selected document,
attaches a chunk id, section and the original quote to every answer, and says
*"Not found in the document"* when the evidence is too weak.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), pure-Python IR algorithms — no LLM API, no network.
- **Frontend**: Vue 3 (local `vue.global.prod.js`), hand-written SVG charts, bilingual EN/ZH.
- **Desktop + Web in one binary**: the EXE serves `0.0.0.0:17859` and opens a chromeless Edge/Chrome
  app window. Closing the window does not stop the backend.

## 1. Demo accounts

| Role  | Username  | Password       |
|-------|-----------|----------------|
| Admin | `admin`   | `Admin@2026`   |
| User  | `student` | `Student@2026` |

Registration is open on the sign-in screen; new accounts get the `user` role. The administrator
console provides user management, the audit log with CSV export, and usage analytics.

## 2. Run from source

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt
.\.venv\Scripts\python app.py          # desktop window + web server
.\.venv\Scripts\python app.py --web    # web server only
```

Open <http://127.0.0.1:17859/>.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\RAGQA.exe` (~12–18 MB) with `App.ico`, CPython, Flask, the algorithms and the frontend
embedded. Runtime data is created next to the EXE (`data\app.db`, `data\logs\app.log`). If the folder is
read-only the data moves to `%LOCALAPPDATA%\AI101FinalPractice\ai101_29_rag_qa\`.

## 4. Features

### Document library

- Built-in bilingual excerpt of a **Computer Networking Protocol Handbook**: 10 sections covering the
  TCP/IP model, IPv4 addressing, TCP lifecycle, congestion control, HTTP, DNS, TLS, UDP/QUIC, NAT and
  troubleshooting (about 6,800 characters per language).
- Paste your own document (200–30,000 characters); it is chunked and indexed immediately and stored in
  the local database.

### Ask page

- Chunking by sentence boundaries into 200–400 character pieces with 40-character overlap.
- Hybrid retrieval: **BM25 + LSA**, with two weight sliders (default 60/40).
- Extractive answers: the most relevant sentences from the top chunks, never generated text.
- Citation cards with chunk id, section, BM25 / LSA / fused scores and the matched sentence.
- Source viewer opens the full document and highlights the cited passage.
- Confidence gauge with four transparent components (score density, query coverage, top-1 margin,
  citation support); below the threshold the answer is replaced by an honest refusal.

### Retrieval debug

- Table of **every** chunk with raw and normalized BM25, raw and normalized LSA cosine, fused score,
  rank and a preview; bar chart of the top 12 fused scores; LSA explained variance per component.

### Built-in evaluation

- 10 questions: 8 answerable across different sections, 2 deliberately outside the document
  (BGP, OSPF). Computes retrieval hit rate (Hit@3), citation coverage, refusal accuracy and average
  confidence for both languages.

### Other pages

- History of questions per account with delete; bilingual UI; dark/light theme; password change;
  feedback; administrator user / audit / analytics pages.

## 5. How AI is applied

| Method                        | Where                                              | Input → output                                                                      |
|-------------------------------|----------------------------------------------------|-------------------------------------------------------------------------------------|
| Sentence-aware chunking       | `chunk_section()`, `chunk_document()`              | section text → chunks of 200–400 chars with 40-char overlap and global offsets      |
| BM25                          | `core.ai_logic.bm25_rank` called from `retrieve()` | query + chunk texts → per-chunk lexical score (k1=1.5, b=0.75), normalized to [0,1] |
| LSA (truncated SVD)           | `lsa_fit()`, `lsa_query()`, `lsa_similarity()`     | TF-IDF matrix → 4 latent dimensions; query projected with right singular vectors    |
| Hybrid fusion                 | `retrieve()`                                       | normalized BM25 and LSA → weighted fused score `(0.6·BM25 + 0.4·LSA)`               |
| Extractive QA                 | `extract_answer()`, `_score_sentence()`            | top-2 chunks → best sentences, with same-section restriction                        |
| Confidence calibration        | `calibrate_confidence()`                           | density, coverage, margin, support → calibrated 0–1 confidence                      |
| Entity grounding / abstention | `_unknown_entities()`, thresholds                  | question entities absent from the document or low fused score → refusal             |

Everything runs locally: no LLM API, no telemetry, no internet dependency.

## 6. HTTP API

| Method & path                              | Purpose                                                                              |
|--------------------------------------------|--------------------------------------------------------------------------------------|
| `POST /api/auth/login`                     | `{username,password}` → `{token,user}`                                               |
| `GET /api/engine/documents`                | document list with chunk/character counts                                            |
| `POST /api/engine/document`                | `{title,text}` → add and index a custom document                                     |
| `GET /api/engine/document?doc=&lang=`      | full text, section offsets and all chunks                                            |
| `POST /api/engine/ask`                     | `{question,doc,lang,weight_bm25,weight_lsa}` → answer (EN+ZH), citations, confidence |
| `GET /api/engine/debug?q=&doc=&lang=`      | every chunk with BM25 / LSA / fused scores                                           |
| `GET /api/engine/eval?lang=both`           | 10-question evaluation with metrics                                                  |
| `GET /api/engine/history`                  | current user's question history                                                      |
| `GET /api/admin/users`, `/audit`, `/stats` | administrator endpoints                                                              |
| `GET /api/health`                          | liveness probe used by the launcher                                                  |

All responses use `{"ok": true, "data": ...}`; errors use `{"ok": false, "error": "..."}` with a 4xx code.

## 7. Troubleshooting

- **Window does not open**: Edge/Chrome missing → the app falls back to the default browser; open
  `http://127.0.0.1:17859/` manually.
- **Port already used**: the launcher reuses the port if it is this app (single instance), otherwise
  scans the next 29 ports; the actual port is in `data/logs/app.log`.
- **Antivirus flags the PyInstaller EXE**: unsigned binary containing only the bundled runtime and this
  project's code; add an exclusion if needed.
- **Custom documents look wrong**: make sure the text is plain UTF-8 (no HTML); it is chunked and
  searched literally.
- **Everything is refused**: the question is probably outside the document, or the fused score and query
  coverage are below the thresholds shown in the sidebar. Rephrase with terms that appear in the text.

## 8. Academic integrity note

The assistant is deliberately extractive and abstains when evidence is weak. This is the project
requirement ("answers with citations, or an honest *not in the document*") and is implemented in
`answer_question()` together with `_unknown_entities()`.
