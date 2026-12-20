"""Measure the RAG system on the question set.

python -m evaluation.run                     all test questions, retrieval and answers (a few minutes)
python -m evaluation.run --split dev         the questions used to choose settings
python -m evaluation.run --compare           retrieval only, for several settings, on the dev questions
python -m evaluation.run --set top_k=3 --set hybrid=false

It uses its own temporary vector database, so it never touches the documents of the application.
"""
import argparse
import json
import os
import shutil
import tempfile
import time
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv

HERE = Path(__file__).parent
load_dotenv(HERE.parent / ".env")

from evaluation import metrics  # noqa: E402
from evaluation.judge import MODEL as JUDGE_MODEL  # noqa: E402
from evaluation.judge import Judge  # noqa: E402
from rag.config import RagConfig  # noqa: E402
from rag.errors import LLMError  # noqa: E402
from rag.indexing import index_document  # noqa: E402
from rag.llm import OllamaClient  # noqa: E402
from rag.pipeline import ask  # noqa: E402
from rag.retrieval import retrieve  # noqa: E402

OWNER = "evaluation"
def load_questions(split=None):
    items = json.loads((HERE / "questions.json").read_text(encoding="utf-8"))
    return [item for item in items if split in (None, "all", item["split"])]


def build_index(config, folder):
    config = config.with_(chroma_dir=str(folder))
    started, count = time.perf_counter(), 0
    for path in sorted((HERE / "documents").iterdir()):
        result = index_document(config, path, owner_id=OWNER, document_id=path.stem, filename=path.name,
                                file_type=path.suffix[1:])
        count += len(result.chunks)
    return config, {"documents": len(list((HERE / "documents").iterdir())), "chunks": count,
                    "seconds": round(time.perf_counter() - started, 2)}


def run_retrieval(config, items):
    rows = []
    for item in items:
        result = retrieve(config, item["question"], OWNER)
        passages = [c.as_dict() for c in result.selected]
        rows.append({**item, "passages": [f"{p['filename']} | {p['location']}" for p in passages],
                     "similarities": [p["similarity"] for p in passages],
                     "retrieval": metrics.retrieval_scores(passages, item["evidence"]) if item["evidence"] else None,
                     "retrieval_seconds": result.seconds})
    return rows


def run_answers(config, items, log=print):
    rows, judge_model = [], Judge()
    with OllamaClient(config) as llm:
        for position, item in enumerate(items, 1):
            for event, value in ask(config, item["question"], OWNER, llm=llm):
                if event == "answer":
                    answer = value
            if answer.status == "error":
                raise LLMError(answer.text)
            passages = [c.as_dict() for c in answer.retrieval.selected]
            correct = metrics.is_correct(item, answer.status, answer.text)
            rows.append({
                **item, "status": answer.status, "answer": answer.text, "checks": answer.checks, "correct": correct,
                "passages": [f"{p['filename']} | {p['location']}" for p in passages],
                "similarities": [p["similarity"] for p in passages],
                "citations": [f"{c['filename']} | {c['location']}" for c in answer.citations],
                "citation_hits": [any(metrics.has_quote(c, e) for e in item["evidence"]) for c in answer.citations],
                "retrieval": metrics.retrieval_scores(passages, item["evidence"]) if item["evidence"] else None,
                "faithful": judge_model.faithful(answer), "retrieval_seconds": round(answer.retrieval.seconds, 4),
                "generation_seconds": round(answer.generation_seconds, 3), "total_seconds": round(answer.total_seconds, 3),
            })
            log(f"{position:>2}/{len(items)} {'ok  ' if correct else 'FAIL'} {answer.status:<9}"
                f"{answer.total_seconds:5.1f}s  {item['type']:<13}{item['question'][:80]}", flush=True)
    return rows


VARIANTS = {
    "Vector search, one vector per chunk": {"hybrid": False, "embed_window": 0},
    "Vector search, windows of 256 tokens": {"hybrid": False, "embed_window": 250},
    "Vector search, windows of 128 tokens": {"hybrid": False},
    "Hybrid search (default)": {},
    "Hybrid search, windows of 256 tokens": {"embed_window": 250},
    "Hybrid search, windows of 64 tokens": {"embed_window": 64},
    "Hybrid search + MMR": {"mmr": True},
    "Fixed chunks, 800 tokens": {"chunk_strategy": "fixed"},
    "Overlapping chunks, 800 / 120": {"chunk_strategy": "overlap"},
    "Paragraph chunks, 400 / 60": {"chunk_size": 400, "chunk_overlap": 60},
    "Paragraph chunks, 200 / 30": {"chunk_size": 200, "chunk_overlap": 30},
    "Top 3": {"top_k": 3},
    "Top 8": {"top_k": 8},
    "Threshold 0.20": {"threshold": 0.20},
    "Threshold 0.30": {"threshold": 0.30},
    "Threshold 0.35": {"threshold": 0.35},
    "Threshold 0.40": {"threshold": 0.40},
}


def compare(base, items, folder):
    table, indexes = [], {}
    for name, changes in VARIANTS.items():
        config = base.with_(**changes)
        key = (config.chunk_strategy, config.chunk_size, config.chunk_overlap, config.embed_window)
        if key not in indexes:
            indexes[key] = build_index(config, folder / f"index{len(indexes)}")
        built, info = indexes[key]
        rows = run_retrieval(config.with_(chroma_dir=built.chroma_dir), items)
        empty = [not r["passages"] for r in rows if not r["evidence"]]
        table.append({"name": name, "chunks": info["chunks"], **metrics.summarise(rows),
                      "nothing_found_when_unanswerable": metrics.mean(empty)})
    return table


def parse_changes(pairs):
    env = {f"KNOWSPHERE_{k.strip().upper()}": v for k, v in (pair.split("=", 1) for pair in pairs)}
    return {**os.environ, **env}


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--split", choices=["dev", "test", "all"], default="test")
    parser.add_argument("--compare", action="store_true")
    parser.add_argument("--set", action="append", default=[], metavar="name=value")
    parser.add_argument("--out", help="file name in evaluation/results")
    args = parser.parse_args()
    config = RagConfig.from_env(parse_changes(args.set))
    results = HERE / "results"
    results.mkdir(exist_ok=True)
    folder = Path(tempfile.mkdtemp(prefix="knowsphere-eval-"))
    try:
        if args.compare:
            split = "dev" if args.split == "test" else args.split
            output, name = {"split": split, "variants": compare(config, load_questions(split), folder)}, "compare.json"
            for row in output["variants"]:
                print(f"{row['name']:<38} chunks {row['chunks']:>3}  P {row['precision_at_k']:.2f}  R {row['recall_at_k']:.2f}"
                      f"  MRR {row['mrr']:.2f}  empty {row['nothing_found_when_unanswerable']:.2f}")
        else:
            config, info = build_index(config, folder)
            rows = run_answers(config, load_questions(args.split))
            output, name = {"split": args.split, "index": info, "summary": metrics.summarise(rows), "rows": rows}, f"{args.split}.json"
            print(json.dumps(output["summary"], indent=1))
        settings = {k: getattr(config, k) for k in ("llm_model", "embedding_model", "temperature", "chunk_strategy", "chunk_size",
                    "chunk_overlap", "embed_window", "top_k", "threshold", "hybrid", "mmr", "compression", "query_expansion", "verify_answers")}
        output = {"created": datetime.now().isoformat(timespec="seconds"), "settings": settings, "judge": JUDGE_MODEL, **output}
        (results / (args.out or name)).write_text(json.dumps(output, indent=1, ensure_ascii=False), encoding="utf-8")
    finally:
        # Chroma keeps its files open on Windows until the program ends.
        shutil.rmtree(folder, ignore_errors=True)


if __name__ == "__main__":
    main()
