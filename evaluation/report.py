"""Write docs/EVALUATION_REPORT.md from the measured results.  Run:  python -m evaluation.report"""
import json
from pathlib import Path

HERE = Path(__file__).parent


def load(name):
    return json.loads((HERE / "results" / name).read_text(encoding="utf-8"))


def summary_table(s, k):
    rows = [("Correct answers", f"{s['answer_correctness']:.0%}"), ("Right decision to answer or refuse", f"{s['abstention_accuracy']:.0%}"),
            ("Refused when the documents have no answer", f"{s['refused_when_it_should']:.0%}"), ("Refused although the answer was there", f"{s['refused_when_it_should_not']:.0%}"),
            ("Citations that point to the right passage", f"{s['citation_correctness']:.0%}"), ("Faithfulness, by the automatic judge", f"{s['faithfulness']:.0%} (too strict, see the report)"),
            (f"Precision@{k}", f"{s['precision_at_k']:.2f}"), (f"Recall@{k}", f"{s['recall_at_k']:.2f}"), ("Mean Reciprocal Rank", f"{s['mrr']:.2f}"),
            ("Average search time", f"{s['retrieval_seconds']:.2f} s"), ("Average generation time, with checks", f"{s['generation_seconds']:.1f} s"), ("Average total time", f"{s['total_seconds']:.1f} s")]
    return "| Measure | Result |\n|---|---|\n" + "\n".join(f"| {a} | {b} |" for a, b in rows)


def main():
    test, dev, compare, judge = load("test.json"), load("dev.json"), load("compare.json"), load("judge.json")
    s, cfg = test["summary"], test["settings"]
    verdicts = [v for r in test["rows"] for v in r["faithful"]]
    types = "\n".join(f"| {k} | {v['correct']} of {v['questions']} |" for k, v in s["by_type"].items())
    variants = "\n".join(f"| {v['name']} | {v['precision_at_k']:.2f} | {v['recall_at_k']:.2f} | {v['mrr']:.2f} |" for v in compare["variants"])
    wrong = "\n".join(f"- **{r['question']}** ({r['status']}): {' '.join(r['answer'].split())}" for r in test["rows"] if not r["correct"])
    text = f"""# Evaluation report

Every number here was measured by `python -m evaluation.run` on {test['created'][:10]}. This file is written by `python -m evaluation.report`.

## Setup

- {test['index']['documents']} sample documents about an invented company: PDF, DOCX and TXT, {test['index']['chunks']} chunks.
- Model `{cfg['llm_model']}`, embeddings `{cfg['embedding_model']}`, top K {cfg['top_k']}, threshold {cfg['threshold']}, hybrid search {'on' if cfg['hybrid'] else 'off'}.
- Laptop with an RTX 4050 (6 GB). Embeddings ran on the processor.
- **{s['questions']} test questions.** They were written after the {dev['summary']['questions']} development questions had been used to choose settings and fix mistakes. The answer logic was not changed after this test.

## Results

{summary_table(s, cfg['top_k'])}

| Question type | Correct |
|---|---|
{types}

On the development questions, {dev['summary']['answer_correctness']:.0%} were correct. That number is not a fair result, because those questions were used to fix mistakes.

## How it is measured

- **Retrieval.** Each question has quotes that must be in the retrieved passages. Precision is low by design: most questions have only one or two relevant passages, and up to {cfg['top_k']} are retrieved.
- **Correct answer.** All expected facts are in the answer, and no forbidden text is. If the documents have no answer, only a refusal is correct. For an ambiguous question, asking back or giving every option is correct.
- **Faithfulness.** A separate language inference model (`{judge['model']}`) decides for each cited sentence if a cited passage proves it.

### The judge makes mistakes

The judge was tested with {judge['pairs']} true and {judge['pairs']} false statements. It accepted {judge['true_accepted']} of the true ones and rejected {judge['false_rejected']} of the false ones.

In the test it rejected {len(verdicts) - sum(verdicts)} of {len(verdicts)} sentences. For the run of 2026-12-20, each of the 16 rejected sentences was compared with the source documents by hand:

- **15 were supported.** An example is "An account is locked after 5 failed login attempts", where the source says "An account is locked for 30 minutes after 5 failed attempts". One of them, about day care, left out that the child must be younger than 6 years.
- **1 was wrong.** The answer about home office days said that the documents give no other conditions. The handbook also says that Wednesday is an office day and that employees on probation work from the office. The automatic check still counted this answer as correct, because it contained the expected facts.

The sentences that the judge accepted were not checked by hand. The measured faithfulness is probably too low, but the exact value is not known.

## Wrong answers

{wrong}

## Search settings compared

Retrieval only, on the {dev['summary']['questions']} development questions. "Default" means the settings above.

| Settings | Precision | Recall | MRR |
|---|---|---|---|
{variants}

## Weak points

- The documents are short and invented. Results on long, real documents can be lower.
- {s['questions']} questions is a small set. One question changes the result by about {100 / s['questions']:.0f} percentage points, and some types have only 2 to 4 questions.
- Conflicting documents are shown with both values, but the status is sometimes "partly answered" instead of "conflict".
- A line removed as a possible attack is not reported in the chat, only in the Retrieval inspector.
"""
    (HERE.parent / "docs" / "EVALUATION_REPORT.md").write_text(text, encoding="utf-8")
    readme = HERE.parent / "README.md"
    content, start, end = readme.read_text(encoding="utf-8"), "<!-- results -->", "<!-- /results -->"
    head, rest = content.split(start, 1)
    table = f"{start}\nMeasured on {s['questions']} test questions that were not used during development:\n\n{summary_table(s, cfg['top_k'])}\n{end}"
    readme.write_text(head + table + rest.split(end, 1)[1], encoding="utf-8")
    print("Wrote docs/EVALUATION_REPORT.md and the table in README.md")


if __name__ == "__main__":
    main()
