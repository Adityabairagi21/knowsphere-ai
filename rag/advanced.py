"""Optional retrieval steps. Each one can be switched off, and the search still works if one fails."""
import logging
import re

import numpy as np

from .chunking import split_sentences
from .errors import LLMError

logger = logging.getLogger(__name__)

REWRITE = """Rewrite the last question so that it can be understood without the conversation.
Put the missing topic from the earlier question into it. If it is already complete, or it starts a new topic, repeat it
unchanged. Do not answer it. Do not add facts. Return only the question, in the same language.

Examples:
Earlier question: When does the library open on weekdays?
Last question: And on Sundays?
Result: When does the library open on Sundays?

Earlier question: When does the library open on weekdays?
Last question: Who repairs the lift?
Result: Who repairs the lift?"""

EXPAND = """Write 2 different search queries that could find the answer to the question in official documents.
Use other words with the same meaning, and the formal terms a document would use.
Do not answer the question. Return one query per line and nothing else."""


def rewrite_question(llm, history, question):
    """Turn a follow-up such as "and for staff?" into a question that stands alone."""
    if not history:
        return question
    talk = "\n".join(f"{m['role']}: {m['content'][:400]}" for m in history[-4:])
    earlier = next((m["content"][:400] for m in reversed(history) if m["role"] == "user"), "")
    try:
        text = llm.complete([{"role": "system", "content": REWRITE},
                             {"role": "user", "content": f"Conversation:\n{talk}\n\nEarlier question: {earlier}\nLast question: {question}\nResult:"}], 80)
    except LLMError as error:
        logger.warning("Question rewriting was skipped: %s", error)
        return question
    lines = text.strip().strip('"').splitlines()
    return lines[0].strip() if lines and 3 <= len(lines[0].strip()) <= 400 else question


def expand_query(llm, question):
    """Return up to two other ways to say the question."""
    try:
        text = llm.complete([{"role": "system", "content": EXPAND}, {"role": "user", "content": question}], 100)
    except LLMError as error:
        logger.warning("Query expansion was skipped: %s", error)
        return []
    lines = [re.sub(r"^\s*(?:[-*•]|\d+[.)])\s*", "", line).strip(' "') for line in text.splitlines()]
    return [line for line in lines if 3 <= len(line) <= 300 and line.lower() != question.lower()][:2]


def reciprocal_rank_fusion(rankings, k=60):
    """Combine ranked lists of ids. Only positions count, so different score scales do not matter."""
    scores = {}
    for ranking in rankings:
        for position, key in enumerate(ranking, start=1):
            scores[key] = scores.get(key, 0.0) + 1.0 / (k + position)
    return scores


def mmr_order(relevance, vectors, limit, balance=0.7):
    """Maximal Marginal Relevance: prefer relevant items that differ from those already chosen."""
    relevance, vectors = np.asarray(relevance, dtype=float), np.asarray(vectors)
    chosen, remaining = [], list(range(len(relevance)))
    similarity = vectors @ vectors.T
    while remaining and len(chosen) < limit:
        scores = [balance * relevance[i] - (1 - balance) * (similarity[i, chosen].max() if chosen else 0)
                  for i in remaining]
        chosen.append(remaining.pop(int(np.argmax(scores))))
    return chosen


def compress(text, query_vector, embedder, keep=6):
    """Keep the sentences closest to the question, with their neighbours, in the original order."""
    sentences = split_sentences(text)
    if len(sentences) <= keep + 2:
        return text
    scores = embedder.encode(sentences) @ query_vector
    wanted = set()
    for i in np.argsort(-scores)[:max(2, keep // 2)]:
        wanted.update(j for j in (i - 1, i, i + 1) if 0 <= j < len(sentences))
    parts, last = [], -1
    for i in sorted(wanted):
        if i != last + 1:
            parts.append("[...]")
        parts.append(sentences[i])
        last = i
    if last != len(sentences) - 1:
        parts.append("[...]")
    return "\n".join(parts)
