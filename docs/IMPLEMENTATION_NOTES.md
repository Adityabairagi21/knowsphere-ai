# Implementation notes

| Phase | Result |
|---|---|
| 1 Setup | Project, settings from `.env`, local Bootstrap, Chart.js and Inter |
| 2 Backend | Custom user with email sign-in, 7 tables, migrations |
| 3 Ingestion | PDF, DOCX, TXT. Damaged, empty, scanned and locked files are refused with a reason |
| 4 Cleaning, chunking | Headers and footers removed, three chunking methods |
| 5 Embeddings | One shared model, batches, windows for long chunks |
| 6 ChromaDB | Persistent. Re-indexing replaces, deleting removes |
| 7 Retrieval | Vector and BM25 search, rank fusion, threshold, duplicates |
| 8 Ollama | Streaming, timeouts, clear errors |
| 9 Grounding | Status line, citation, number and sentence checks, second look |
| 10 Frontend | 9 pages, checked at 320, 375, 768, 1024 and 1440 pixels |
| 11 Inspector, analytics | Scores and reasons for every passage |
| 12 Tests, evaluation | See the README and the evaluation report |
| 13 Security | Owner checks, CSP, CSRF, limits, safe file handling |
| 14 Documentation | README, architecture, evaluation report |

## Problems found while testing

- **Long chunks were partly invisible.** MiniLM reads 256 tokens, and the chunks have 800. Embedding in windows fixed it.
- **The model copied the explanation of its status line into answers.** The prompt format was changed.
- **The second check rejected correct answers** when it judged all sentences at once. It now judges one sentence at a time, against only the passages it cites.
- **Questions with two parts were refused** when only one part could be answered. The second look was added.
- **Follow-up questions were not rewritten.** Two examples in the prompt fixed it.
- **One injection pattern was missed** ("disregard the rules above"). A test found it.
