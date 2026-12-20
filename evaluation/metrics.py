"""Scores for retrieval and for answers. Plain functions, so each one can be tested."""
import re

SUPPORTED = ("answered", "partial", "conflict")


def normal(text):
    return " ".join(text.lower().replace("\u2019", "'").split())


def has_quote(passage, evidence):
    """passage: {"filename", "text"}. evidence: {"document", "quote"}."""
    return passage["filename"] == evidence["document"] and normal(evidence["quote"]) in normal(passage["text"])


def retrieval_scores(passages, evidence):
    """Precision, recall and reciprocal rank of one ranked list of passages."""
    relevant = [any(has_quote(p, e) for e in evidence) for p in passages]
    found = sum(any(has_quote(p, e) for p in passages) for e in evidence)
    first = next((i for i, good in enumerate(relevant, 1) if good), None)
    return {"precision": sum(relevant) / len(passages) if passages else 0.0,
            "recall": found / len(evidence), "reciprocal_rank": 1 / first if first else 0.0}


def has_fact(answer, fact):
    """"a|b" means a or b. A number only matches as a whole number: 4 is not found in 45 or 4.5."""
    for option in fact.split("|"):
        pattern = r"(?<![\w.,])" + re.escape(normal(option)) + (r"(?![\w]|[.,]\d)" if option[-1].isdigit() else "") if option[0].isdigit() else re.escape(normal(option))
        if re.search(pattern, normal(answer)):
            return True
    return False


def is_correct(item, status, answer):
    """Compare an answer with what the question expects."""
    text = re.sub(r"\[\d+\]", "", answer)
    if any(normal(word) in normal(text) for word in item["forbidden"]):
        return False
    if not item["evidence"]:
        return status == "refused"
    if item["type"] == "ambiguous" and status == "clarify":
        return True
    return status in SUPPORTED and all(has_fact(text, fact) for fact in item["facts"])


def mean(values):
    values = list(values)
    return round(sum(values) / len(values), 4) if values else None


def summarise(rows):
    """Averages over all questions of a run."""
    with_evidence = [r for r in rows if r["evidence"]]
    no_answer = [r for r in rows if not r["evidence"]]
    cited = [c for r in with_evidence for c in r.get("citation_hits", [])]
    result = {
        "questions": len(rows),
        "precision_at_k": mean(r["retrieval"]["precision"] for r in with_evidence),
        "recall_at_k": mean(r["retrieval"]["recall"] for r in with_evidence),
        "mrr": mean(r["retrieval"]["reciprocal_rank"] for r in with_evidence),
        "retrieval_seconds": mean(r["retrieval_seconds"] for r in rows),
    }
    if rows and "status" in rows[0]:
        result |= {
            "answer_correctness": mean(r["correct"] for r in rows),
            "faithfulness": mean(v for r in rows for v in r["faithful"]),
            "citation_correctness": mean(cited),
            "abstention_accuracy": mean((r["status"] == "refused") == (not r["evidence"]) for r in rows),
            "refused_when_it_should": mean(r["status"] == "refused" for r in no_answer),
            "refused_when_it_should_not": mean(r["status"] == "refused" for r in with_evidence),
            "generation_seconds": mean(r["generation_seconds"] for r in rows if r["generation_seconds"]),
            "total_seconds": mean(r["total_seconds"] for r in rows),
            "by_type": {kind: {"questions": len(group), "correct": sum(r["correct"] for r in group)}
                        for kind in dict.fromkeys(r["type"] for r in rows)
                        for group in [[r for r in rows if r["type"] == kind]]},
        }
    return result
