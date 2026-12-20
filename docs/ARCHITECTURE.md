# Architecture

```
Browser ── Django views and REST API ── accounts, library, chat, insights ── SQLite / MySQL
                                                   │
                                                   ▼
                                           rag/ (no Django)
   upload:   validation → extraction → cleaning → chunking → embeddings → ChromaDB
   question: preprocessing → query embedding → vector + keyword search → fusion → relevance filter
             → context → prompt → Ollama → checks → answer with citations
```

## Modules in `rag/`

| File | Responsibility |
|---|---|
| `config.py` | All settings, read from `KNOWSPHERE_*` variables and validated |
| `validation.py` | File name, type, size and real content |
| `extraction.py` | PDF pages, DOCX sections and tables, TXT encodings |
| `cleaning.py` | Text normalisation, headers and footers |
| `chunking.py` | Fixed, overlapping and paragraph-aware chunks |
| `embeddings.py` | The embedding model, loaded once, and windows |
| `vector_store.py` | ChromaDB: replace, search, filter, delete |
| `indexing.py` | Joins the steps from file to vectors |
| `keyword.py` | BM25 |
| `advanced.py` | Question rewriting, expansion, RRF, MMR, compression |
| `retrieval.py` | Search, relevance filter, duplicates, top K, reasons |
| `guard.py` | Removes hidden instructions from passages |
| `prompts.py` | System rules, numbered sources, context budget |
| `llm.py` | Ollama client with timeouts and clear errors |
| `checks.py` | Citations, numbers, sentence check |
| `pipeline.py` | Runs a question through all steps |

`rag/` does not import Django. The evaluation uses the same code as the website.

## Data model

| Table | Main fields |
|---|---|
| User | username, email, password (hashed), created_at, rag_settings |
| Document | owner, filename, file, file_type, sha256, status, error, page_count, chunk_count, index_settings |
| DocumentChunk | document, chunk_index, page_number, section, content, vector_id |
| Conversation | user, title |
| Message | conversation, role, content, status, checks |
| Citation | message, document, number, page_number, location, excerpt, similarity |
| QueryLog | user, question, candidates, retrieved_chunks, answer_status, times |

Each vector in ChromaDB carries `owner_id`, `document_id`, `chunk_id`, `chunk_index`, `page_number`, `section`, `filename`, `file_type` and `upload_timestamp`. The chunk text is stored as the Chroma document.

## Decisions

**Windows.** MiniLM ignores text after 256 tokens. Each chunk is embedded in windows of 128 tokens that share one chunk ID. The search uses the best window, and the model receives the whole chunk.

**Hybrid search.** Embeddings miss codes and rare names. BM25 finds them. Rank fusion needs no common score scale.

**Four safeguards against invented answers.**
1. The relevance filter. If nothing passes, the model is not asked.
2. The prompt. The model must choose a status: answered, partial, conflict, clarify or not found.
3. Fixed checks. A citation must exist, and a number must be in the sources.
4. A second check of each sentence by the model, against only the passages it cites.

**Second look.** Small models give up too early on questions with several parts. After "not found", the model is asked once for word-for-word quotes. Only quotes that are really in the sources count.

**Deletion.** Vectors are deleted first, then the database rows, the file, and the stored text in old answers and logs.

## Security

- Every query is filtered by owner, in the database and in ChromaDB. Other people's data gives 404.
- Uploads are stored under random names, outside the static files, and served only by a view that checks the owner.
- Content Security Policy without inline scripts. Document and model text is added to the page as text, never as HTML.
- CSRF protection, hashed passwords, a lock after 5 wrong sign-ins, and request limits.
- Secrets are only in `.env`. Errors shown to users contain no internal details.
- Set `DJANGO_DEBUG=false` and `DJANGO_HTTPS=true` on a server.
