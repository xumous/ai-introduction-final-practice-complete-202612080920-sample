# Travel Translator — AI Introduction Final Practice (Project 12)

An offline, four-language travel translator (Chinese / English / Japanese / Korean) with a 120-sentence
phrasebook, an 88-entry dictionary, real language identification, a two-way dialogue mode, browser
speech input/output and an attention heatmap that shows how tokens line up.

- **Backend**: Python 3.11+ / Flask, SQLite (stdlib), rule + statistics MT in pure Python (no API calls).
- **Frontend**: Vue 3 (local `vue.global.prod.js`), SVG charts, bilingual EN/ZH.
- **Desktop + web in one binary**: the EXE serves `0.0.0.0:17842` and opens a chromeless Edge window;
  closing the window keeps the backend alive.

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

Open <http://127.0.0.1:17842/>.

## 3. Build the single-file EXE

```powershell
powershell -NoProfile -ExecutionPolicy Bypass -File .\build.ps1
```

Result: `dist\TravelTranslator.exe` (~14–15 MB, icon embedded).

## 4. Features

- **Four languages**: Chinese, English, Japanese, Korean, any direction (12 ordered pairs + auto).
- **Phrasebook**: 120 travel sentences in 5 categories (dining, directions, shopping, hotel, emergency),
  four languages each, searchable, one click loads it into the translator.
- **Dictionary**: 88 entries used for word-level fallback translation, always reported as such.
- **Translation result**: translation, detected language with a probability bar per language, method
  (`phrase` / `dictionary` / `mixed`), confidence, sentence-by-sentence breakdown, unknown words,
  and a **token alignment heatmap** (source tokens × target tokens, softmax attention weights).
- **Two-way dialogue mode**: you speak your language, the partner answers in theirs; both directions are
  translated, shown as chat bubbles and kept in the session.
- **Speech**: `SpeechRecognition` for input and `speechSynthesis` for output, with explicit warnings
  when the browser does not support them (no dead buttons).
- **History**: every translation stored per account, reusable with one click.
- Bilingual UI (English default), dark/light theme, password change, feedback, admin console
  (users / audit / analytics).

## 5. How AI is applied (course requirement mapping)

| Method                                      | Code location                                             | Input → output                                                                                                                                                                                                                                     |
|---------------------------------------------|-----------------------------------------------------------|----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|
| **Phrase-based machine translation**        | `domain/engine.py` → `match_phrase()`, `translate_text()` | sentence → longest exact match against the 120-sentence translation memory; otherwise a token-overlap similarity ≥ 0.86 is accepted as a fuzzy match (confidence 0.60–0.95).                                                                       |
| **Dictionary MT with greedy longest match** | `dictionary_translate()`                                  | sentence → word-by-word translation. Chinese/Japanese scan characters with longest-term-first matching; English/Korean scan whitespace tokens (so `where` can never match inside `is`). English function words are dropped when the target is CJK. |
| **Language identification**                 | `detect_language()`, `script_counts()`                    | text → script counts (Han / Kana / Hangul / Latin) + dictionary coverage → softmax over four languages. Kana ⇒ Japanese, Hangul ⇒ Korean, Han ⇒ Chinese unless a lexicon vote says otherwise.                                                      |
| **Surface tokenisation**                    | `surface_tokens()`                                        | text → ordered tokens (latin word, number, single Han character, kana run, hangul run, punctuation) used for alignment and dictionary matching.                                                                                                    |
| **Softmax attention alignment**             | `attention_alignment()`, `_anchor()`, `_char_embedding()` | source tokens + target tokens → weight matrix. Score = 1.6 × dictionary anchor + 0.9 × positional kernel + 0.5 × character-embedding cosine, then softmax per source token. Rendered with `UI.heatmap`.                                            |
| **Rule-based post-editing**                 | `_sentence_rule()`                                        | translated string + question flag → language-specific punctuation / question ending.                                                                                                                                                               |

Everything is local: no translation API, no LLM, no network at runtime.

## 6. Project layout

```
12_travel_translator/
  app.py                  entry point + META + seed accounts
  core/                   shared infrastructure (store, server, launcher, mini_ai, ai_logic)
  domain/engine.py        120 phrases, 88-entry dictionary, detection, MT, attention, routes
  web/app.js              full Vue application (translator, dialogue, phrasebook, history, settings, admin)
  web/style.css           project styles (language bar, bubbles, phrase cards, heatmap, responsive)
  build.ps1 / App.ico
  README.md / README.zh-CN.md
```

## 7. HTTP API

| Method & path                                                         | Purpose                                                                                                                                                 |
|-----------------------------------------------------------------------|---------------------------------------------------------------------------------------------------------------------------------------------------------|
| `POST /api/engine/translate`                                          | `{text, source, target, mode}` → translation, detected language + probabilities, method, confidence, sentences, tokens, alignment matrix, unknown words |
| `POST /api/engine/detect`                                             | `{text}` → language, probability distribution, script counts, tokens                                                                                    |
| `GET /api/engine/phrases?category=&q=`                                | phrasebook items (four languages) + categories                                                                                                          |
| `GET /api/engine/languages`                                           | supported languages (with speech codes), categories, phrase/dictionary counts                                                                           |
| `GET /api/engine/history`                                             | this account's translation history                                                                                                                      |
| `POST /api/auth/login`, `GET /api/auth/me`, `POST /api/auth/password` | shared authentication                                                                                                                                   |
| `GET/POST/PATCH/DELETE /api/admin/users...`                           | administrator user management                                                                                                                           |
| `GET /api/admin/audit`, `/api/admin/stats`, `/api/admin/audit.csv`    | audit and analytics                                                                                                                                     |
| `GET /api/health`                                                     | liveness probe                                                                                                                                          |

Success: `{"ok": true, "data": ...}`; failure: `{"ok": false, "error": "..."}` with 4xx.

## 8. Troubleshooting

- **Microphone does nothing**: `SpeechRecognition` needs Chrome/Edge and HTTPS or `localhost`.
  The app shows a toast telling you to type instead.
- **No voice output**: `speechSynthesis` may lack a voice for the selected language; the text is still
  shown, and the app reports the limitation instead of failing silently.
- **Port in use**: the launcher reuses the port when it is this app, otherwise scans the next 29 ports
  (the actual port is in `data/logs/app.log`).
- **Forgot admin password**: delete `data/app.db` and restart to reseed (data loss).

## 9. Design notes

- The 120 phrases are the primary quality carrier: they give human-quality output for the situations a
  tourist actually meets, while the dictionary fallback is clearly labelled as such.
- The alignment matrix is a real attention computation (scaled dot-product style with designed features),
  not a decorative picture: dictionary anchors light up the diagonal-ish cells and the positional kernel
  fills in the rest.
- `translate` accepts `mode: "dialog"` only to tag history; the translation itself is direction-based,
  so the same endpoint serves both the single-sentence and the dialogue screens.
