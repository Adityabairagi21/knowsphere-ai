"""Find the passages that can answer a question, and say why each one was kept or dropped."""
import logging
import re
import threading
import time

from . import advanced
from .embeddings import get_embedder
from .guard import remove_injections
from .keyword import KeywordIndex, tokenize
from .types import Candidate, Retrieval
from .vector_store import get_store

logger = logging.getLogger(__name__)

# A passage below the similarity threshold is still accepted when it contains nearly all
# the words of the question and is not far below the threshold.
KEYWORD_COVERAGE = 0.75
KEYWORD_MARGIN = 0.12
DUPLICATE_OVERLAP = 0.9

_keyword_cache = {}
_keyword_lock = threading.Lock()


def preprocess_question(question):
    """Remove control characters and extra spaces. The wording is not changed."""
    return " ".join(re.sub(r"[\x00-\x1f\x7f]", " ", question).split())


def _keyword_index(store, owner_id, document_ids):
    key = (id(store), str(owner_id), None if document_ids is None else tuple(sorted(map(str, document_ids))))
    with _keyword_lock:
        cached = _keyword_cache.get(key)
        if cached and cached[0] == store.version:
            return cached[1]
        version = store.version
        index = KeywordIndex(store.chunks(owner_id, document_ids))
        if len(_keyword_cache) > 50:
            _keyword_cache.clear()
        _keyword_cache[key] = (version, index)
        return index


def retrieve(config, question, owner_id, document_ids=None, history=None, llm=None):
    """Search the documents of one owner. Nothing is selected if nothing is relevant."""
    started = time.perf_counter()
    embedder, store = get_embedder(config), get_store(config)
    processed = preprocess_question(question)
    if config.query_rewrite and history and llm:
        processed = advanced.rewrite_question(llm, history, processed)
    queries = [processed]
    if config.query_expansion and llm:
        queries += advanced.expand_query(llm, processed)

    vectors = embedder.encode(queries)
    found, rankings, coverage = {}, [], {}
    for vector in vectors:
        hits = store.search(vector, owner_id, config.candidates, document_ids)
        for chunk, similarity in hits:
            candidate = found.setdefault(chunk.id, Candidate(chunk))
            candidate.similarity = max(candidate.similarity, similarity)
        rankings.append([chunk.id for chunk, _ in hits])
    if config.hybrid:
        index = _keyword_index(store, owner_id, document_ids)
        for query in queries:
            hits = index.search(query, config.candidates // 2)
            for chunk, score, share in hits:
                candidate = found.setdefault(chunk.id, Candidate(chunk))
                candidate.keyword_score = max(candidate.keyword_score, score)
                coverage[chunk.id] = max(coverage.get(chunk.id, 0), share)
            rankings.append([chunk.id for chunk, _, _ in hits])
        # Keyword hits that the vector search did not return still need a similarity.
        unscored = [key for key, c in found.items() if not c.similarity]
        for key, parts in store.vectors(unscored).items():
            found[key].similarity = float((parts @ vectors.T).max())

    if config.hybrid or len(queries) > 1:
        fused = advanced.reciprocal_rank_fusion(rankings)
        for key, candidate in found.items():
            candidate.rank_score = fused[key]
    else:
        for candidate in found.values():
            candidate.rank_score = candidate.similarity
    ranked = sorted(found.values(), key=lambda c: (-c.rank_score, -c.similarity))

    relevant = _filter(config, ranked, coverage)
    _select(config, relevant, store)
    for candidate in ranked:
        if candidate.selected:
            text, candidate.flagged_lines = remove_injections(candidate.chunk.text)
            candidate.context_text = advanced.compress(text, vectors[0], embedder) if config.compression else text
    ranked.sort(key=lambda c: not c.selected)
    return Retrieval(question, processed, queries, ranked, time.perf_counter() - started)


def _filter(config, ranked, coverage):
    """Drop passages that are not relevant enough, and repeated text."""
    relevant, word_sets = [], []
    for candidate in ranked:
        if candidate.similarity < config.threshold:
            near = candidate.similarity >= config.threshold - KEYWORD_MARGIN
            if not (near and coverage.get(candidate.chunk.id, 0) >= KEYWORD_COVERAGE):
                candidate.reason = f"Below the relevance threshold ({config.threshold:.2f})"
                continue
            candidate.reason = "Kept for its keyword match"
        words = set(tokenize(candidate.chunk.text))
        if any(words and len(words & other) / len(words | other) >= DUPLICATE_OVERLAP for other in word_sets):
            candidate.reason = "Repeats a passage that ranked higher"
            continue
        word_sets.append(words)
        relevant.append(candidate)
    return relevant


def _select(config, relevant, store):
    if config.mmr and len(relevant) > config.top_k:
        stored = store.vectors([c.chunk.id for c in relevant])
        order = advanced.mmr_order([c.similarity for c in relevant],
                                   [stored[c.chunk.id].mean(axis=0) for c in relevant],
                                   config.top_k, config.mmr_lambda)
        chosen = [relevant[i] for i in order]
    else:
        chosen = relevant[:config.top_k]
    for candidate in relevant:
        candidate.selected = any(candidate is c for c in chosen)
        if candidate.selected:
            candidate.reason = candidate.reason or "Relevant"
        else:
            candidate.reason = f"Relevant, but outside the top {config.top_k}"
