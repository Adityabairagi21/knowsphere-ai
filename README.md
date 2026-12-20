# KnowSphere AI

An assistant that answers questions from your own documents, shows the page each answer came from, and says so when the documents do not contain the answer.

![Chat](docs/screenshots/chat.png)

## Problem

People lose time searching long policies, manuals and reports. A general chatbot answers quickly, but it can invent facts and cannot show where an answer came from. KnowSphere AI uses Retrieval-Augmented Generation (RAG): it first finds the relevant passages in the uploaded documents, then lets a language model answer **only** from those passages.

## Objectives

- Read PDF, DOCX and TXT files and search all of them together.
- Answer in plain language, with the document name and page for every answer.
- Refuse when the documents do not contain the answer.
- Show what the search did (Retrieval inspector) and measure how well it works (Evaluation).
- Run completely on one computer. No document leaves it.

## Technology

| Part | Used |
|---|---|
| Frontend | HTML, CSS, JavaScript, Bootstrap 5, Chart.js (all served locally) |
| Backend | Python 3.12, Django 5.2, Django REST Framework |
| Database | SQLite, or MySQL through `DATABASE_URL` |
| Language model | Any Ollama model. Default: `qwen3:4b-instruct-2507-q4_K_M` |
| Embeddings | Sentence Transformers, `all-MiniLM-L6-v2` (384 dimensions) |
| Vector database | ChromaDB, stored in `storage/chroma` |
| Documents | PyMuPDF, python-docx |
| Tests | pytest, pytest-django |

## Installation (Windows)

You need Python 3.12 and [Ollama](https://ollama.com/download).

```powershell
cd knowsphere-ai
py -3.12 -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
copy .env.example .env
python -c "import secrets; print(secrets.token_urlsafe(50))"
```

Put the printed key in `.env` as `DJANGO_SECRET_KEY`. On Linux or macOS use `source .venv/bin/activate` and `cp`.

### Ollama and the language model

```powershell
ollama pull qwen3:4b-instruct-2507-q4_K_M
```

To use another model, for example `llama3.1`, pull it and change `KNOWSPHERE_LLM_MODEL` in `.env`, or choose it on the Settings page. A model of about 4 billion parameters fits in 6 GB of graphics memory.

If Ollama is not installed but Docker is: `docker compose up -d`, then `docker compose exec ollama ollama pull qwen3:4b-instruct-2507-q4_K_M`.

The embedding model (about 90 MB) is downloaded by itself on first use.

### Database and start

```powershell
python manage.py migrate
python manage.py runserver
```

Open http://127.0.0.1:8000 and create an account. The files in `evaluation/documents` are good for a first try.

For MySQL, run `pip install mysqlclient` and set `DATABASE_URL=mysql://user:password@127.0.0.1:3306/knowsphere`. The models use no SQLite-only features, but this project was only tested with SQLite.

## How an answer is made

1. **Validation.** Type, size and real content of the file are checked. Duplicates are refused.
2. **Extraction.** Text is read page by page (PDF) or section by section (DOCX).
3. **Cleaning.** Spaces, control characters, ligatures, and repeated headers and footers.
4. **Chunking.** By paragraphs, 800 tokens with 120 overlap. A chunk never crosses a page, so page numbers are exact.
5. **Embedding.** MiniLM reads at most 256 tokens, so an 800-token chunk is embedded in windows of 128 tokens. Without this, the end of long chunks cannot be found.
6. **Retrieval.** Vector search and BM25 keyword search, combined with Reciprocal Rank Fusion. Passages below the similarity threshold and repeated passages are dropped.
7. **Prompt.** Numbered sources, strict rules, and lines that look like hidden instructions removed.
8. **Generation.** Ollama streams the answer.
9. **Checks.** Citations must exist, numbers must be in the sources, and each sentence is checked again. Unsupported sentences are removed. If nothing is left, the answer is a refusal.

More detail: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Pages

| Page | What it does |
|---|---|
| Dashboard | Totals, recent activity, system status |
| Chat | Streaming answers, sources, conversation history, search in chosen documents |
| Documents | Upload, status, open, re-index, delete |
| Retrieval inspector | Every passage found, its scores, and why it was used or dropped |
| Analytics | Questions, results, response time, document usage |
| Evaluation | Measured quality |
| Settings | Model, search and chunk settings for each user |

## API

All endpoints need a signed-in session, and a CSRF token for changes.

| Method | URL | Purpose |
|---|---|---|
| GET, POST | `/api/documents/` | List, upload (`file`) |
| GET, DELETE | `/api/documents/<id>/` | Details, delete |
| POST | `/api/documents/<id>/reindex/` | Index again |
| POST | `/api/documents/reindex/` | Index all again |
| POST | `/api/ask/` | `{"question", "conversation"?, "documents"?}` |
| POST | `/api/search/` | Search without an answer |
| GET | `/api/conversations/`, `/api/conversations/<id>/` | History |
| DELETE | `/api/conversations/<id>/` | Delete a conversation |
| GET | `/api/status/` | System status |

`/api/ask/` returns one JSON object per line: `start`, `stage`, `token` and finally `answer`.

## Tests

```powershell
pytest -m "not ollama"    # no Ollama needed
pytest -m ollama          # uses the real model
```

## Evaluation

```powershell
python -m evaluation.run              # answers to the test questions, a few minutes
python -m evaluation.run --compare    # compares search settings
python -m evaluation.judge            # measures the judge itself
python -m evaluation.report           # writes the report from the results
```

<!-- results -->
Measured on 51 test questions that were not used during development:

| Measure | Result |
|---|---|
| Correct answers | 96% |
| Right decision to answer or refuse | 98% |
| Refused when the documents have no answer | 100% |
| Refused although the answer was there | 3% |
| Citations that point to the right passage | 98% |
| Faithfulness, by the automatic judge | 65% (too strict, see the report) |
| Precision@5 | 0.41 |
| Recall@5 | 0.97 |
| Mean Reciprocal Rank | 0.96 |
| Average search time | 0.08 s |
| Average generation time, with checks | 3.1 s |
| Average total time | 3.0 s |
<!-- /results -->

Method, results and weak points: [docs/EVALUATION_REPORT.md](docs/EVALUATION_REPORT.md).

## Screenshots

| | |
|---|---|
| ![Dashboard](docs/screenshots/dashboard.png) | ![Documents](docs/screenshots/documents.png) |
| ![Inspector](docs/screenshots/inspector.png) | ![Analytics](docs/screenshots/analytics.png) |
| ![Evaluation](docs/screenshots/evaluation.png) | ![Settings](docs/screenshots/settings.png) |

## Limitations

- A small local model makes mistakes. The checks catch many of them, not all. Always open the source for important decisions.
- Scanned PDFs are refused, because there is no OCR.
- DOCX pages are only known if Word saved its page breaks. Otherwise the section is shown.
- An answer that runs across two pages can be cut at the page break.
- MiniLM was trained on English. Questions in Hindi or Hinglish often fail.
- Indexing runs inside the web process, so run one server process only.

## Future improvements

OCR, a multilingual embedding model, a re-ranking model, a separate worker for indexing, and shared team libraries.
