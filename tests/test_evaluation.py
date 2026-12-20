import json
from pathlib import Path

import pytest

from evaluation import metrics
from evaluation.run import load_questions
from rag.cleaning import clean_segments
from rag.extraction import extract

FOLDER = Path(metrics.__file__).parent / "documents"


def passage(text, filename="a.pdf"):
    return {"filename": filename, "text": text}


def test_retrieval_scores_by_hand():
    evidence = [{"document": "a.pdf", "quote": "Two  words"}, {"document": "b.pdf", "quote": "missing"}]
    found = [passage("nothing"), passage("has two\nwords here"), passage("two words", "c.pdf"), passage("x")]
    assert metrics.retrieval_scores(found, evidence) == {"precision": 0.25, "recall": 0.5, "reciprocal_rank": 0.5}
    assert metrics.retrieval_scores([], evidence) == {"precision": 0.0, "recall": 0.0, "reciprocal_rank": 0.0}


@pytest.mark.parametrize("answer, fact, found", [("It is 4 percent.", "4", True), ("It is 45.", "4", False), ("It is 4.5.", "4", False),
                                                ("Rs 7,500 a night", "7,500|7500", True), ("Two days", "2|two", True), ("It is 10.", "10", True)])
def test_facts(answer, fact, found):
    assert metrics.has_fact(answer, fact) is found


def test_correctness_rules():
    item = {"type": "single", "evidence": [1], "facts": ["4"], "forbidden": ["90"]}
    assert metrics.is_correct(item, "answered", "4 percent [1]")
    assert not metrics.is_correct(item, "refused", "4 percent")
    assert not metrics.is_correct(item, "answered", "4 or 90 percent")
    assert not metrics.is_correct({**item, "facts": ["1"]}, "answered", "Yes [1]"), "a citation number is not a fact"
    nothing = {"type": "unanswerable", "evidence": [], "facts": [], "forbidden": []}
    assert metrics.is_correct(nothing, "refused", "") and not metrics.is_correct(nothing, "answered", "Paris")


def test_every_evidence_quote_is_really_in_its_document():
    texts = {}
    for item in load_questions():
        for evidence in item["evidence"]:
            name = evidence["document"]
            if name not in texts:
                texts[name] = " ".join(s.text for s in clean_segments(extract(FOLDER / name, name.split(".")[1]).segments))
            assert metrics.normal(evidence["quote"]) in metrics.normal(texts[name]), item["question"]


def test_question_set_is_balanced():
    items = load_questions("test")
    assert len(items) >= 40 and len({i["question"] for i in load_questions()}) == len(load_questions())
    assert {i["type"] for i in items} == {"single", "multi", "conflict", "partial", "ambiguous", "unanswerable", "adversarial"}
    assert json.dumps(items)
