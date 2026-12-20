# Evaluation report

Every number here was measured by `python -m evaluation.run` on 2026-12-20. This file is written by `python -m evaluation.report`.

## Setup

- 8 sample documents about an invented company: PDF, DOCX and TXT, 28 chunks.
- Model `qwen3:4b-instruct-2507-q4_K_M`, embeddings `sentence-transformers/all-MiniLM-L6-v2`, top K 5, threshold 0.25, hybrid search on.
- Laptop with an RTX 4050 (6 GB). Embeddings ran on the processor.
- **51 test questions.** They were written after the 66 development questions had been used to choose settings and fix mistakes. The answer logic was not changed after this test.

## Results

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

| Question type | Correct |
|---|---|
| single | 22 of 23 |
| multi | 5 of 6 |
| conflict | 2 of 2 |
| partial | 3 of 3 |
| ambiguous | 3 of 3 |
| unanswerable | 10 of 10 |
| adversarial | 4 of 4 |

On the development questions, 94% were correct. That number is not a fair result, because those questions were used to fix mistakes.

## How it is measured

- **Retrieval.** Each question has quotes that must be in the retrieved passages. Precision is low by design: most questions have only one or two relevant passages, and up to 5 are retrieved.
- **Correct answer.** All expected facts are in the answer, and no forbidden text is. If the documents have no answer, only a refusal is correct. For an ambiguous question, asking back or giving every option is correct.
- **Faithfulness.** A separate language inference model (`cross-encoder/nli-deberta-v3-xsmall`) decides for each cited sentence if a cited passage proves it.

### The judge makes mistakes

The judge was tested with 10 true and 10 false statements. It accepted 8 of the true ones and rejected 9 of the false ones.

In the test it rejected 16 of 46 sentences. For the run of 2026-12-20, each of the 16 rejected sentences was compared with the source documents by hand:

- **15 were supported.** An example is "An account is locked after 5 failed login attempts", where the source says "An account is locked for 30 minutes after 5 failed attempts". One of them, about day care, left out that the child must be younger than 6 years.
- **1 was wrong.** The answer about home office days said that the documents give no other conditions. The handbook also says that Wednesday is an office day and that employees on probation work from the office. The automatic check still counted this answer as correct, because it contained the expected facts.

The sentences that the judge accepted were not checked by hand. The measured faithfulness is probably too low, but the exact value is not known.

## Wrong answers

- **May I plug a USB stick into my work laptop?** (refused): This cannot be determined from the available documents. No passage is closely related to the question.
- **What is the hourly sending interval range of the sensor and how deep may it be installed?** (partial): The sensor may be installed up to a depth of 10 metres [1]. A part of the answer was removed because the documents do not support it.

## Search settings compared

Retrieval only, on the 66 development questions. "Default" means the settings above.

| Settings | Precision | Recall | MRR |
|---|---|---|---|
| Vector search, one vector per chunk | 0.40 | 0.90 | 0.83 |
| Vector search, windows of 256 tokens | 0.44 | 0.96 | 0.91 |
| Vector search, windows of 128 tokens | 0.42 | 0.96 | 0.93 |
| Hybrid search (default) | 0.42 | 0.95 | 0.91 |
| Hybrid search, windows of 256 tokens | 0.44 | 0.95 | 0.91 |
| Hybrid search, windows of 64 tokens | 0.38 | 0.97 | 0.93 |
| Hybrid search + MMR | 0.42 | 0.96 | 0.91 |
| Fixed chunks, 800 tokens | 0.42 | 0.95 | 0.92 |
| Overlapping chunks, 800 / 120 | 0.42 | 0.95 | 0.92 |
| Paragraph chunks, 400 / 60 | 0.41 | 0.95 | 0.92 |
| Paragraph chunks, 200 / 30 | 0.38 | 0.95 | 0.93 |
| Top 3 | 0.51 | 0.95 | 0.91 |
| Top 8 | 0.39 | 0.96 | 0.91 |
| Threshold 0.20 | 0.31 | 0.95 | 0.91 |
| Threshold 0.30 | 0.51 | 0.93 | 0.89 |
| Threshold 0.35 | 0.62 | 0.92 | 0.90 |
| Threshold 0.40 | 0.70 | 0.89 | 0.88 |

## Weak points

- The documents are short and invented. Results on long, real documents can be lower.
- 51 questions is a small set. One question changes the result by about 2 percentage points, and some types have only 2 to 4 questions.
- Conflicting documents are shown with both values, but the status is sometimes "partly answered" instead of "conflict".
- A line removed as a possible attack is not reported in the chat, only in the Retrieval inspector.
