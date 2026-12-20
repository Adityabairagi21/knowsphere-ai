"""Question -> retrieval -> prompt -> Ollama -> checks -> answer with citations."""
import json
import logging
import re
import time
from dataclasses import dataclass, field

from . import checks, prompts
from .embeddings import get_embedder
from .errors import LLMError, RagError
from .llm import OllamaClient
from .retrieval import retrieve
from .types import Retrieval

logger = logging.getLogger(__name__)

ANSWERED, PARTIAL, CONFLICT = "answered", "partial", "conflict"
CLARIFY, REFUSED, ERROR = "clarify", "refused", "error"
SUPPORTED = (ANSWERED, PARTIAL, CONFLICT)
STATUS_LINE = re.compile(r"^\W*STATUS\W+(ANSWERED|PARTIAL|CONFLICT|CLARIFY|NOT[_ ]FOUND)\b(.*)", re.IGNORECASE)

NO_DOCUMENTS = "You have no indexed documents yet. Upload a document first, then ask again."
NOT_RELEVANT = ("This cannot be determined from the available documents. "
                "No passage is closely related to the question.")
NOT_STATED = ("This cannot be determined from the available documents. "
              "Related passages were found, but they do not state the answer.")
NOT_VERIFIED = ("This cannot be determined from the available documents. "
                "A draft answer was written, but it could not be confirmed in the sources, so it is not shown.")
REMOVED_PART = "A part of the answer was removed because the documents do not support it."


@dataclass
class Answer:
    status: str
    text: str
    retrieval: Retrieval | None = None
    citations: list[dict] = field(default_factory=list)
    checks: list[str] = field(default_factory=list)
    generation_seconds: float = 0.0
    total_seconds: float = 0.0


def ask(config, question, owner_id, document_ids=None, history=None, llm=None):
    """Answer one question. Yields events; the last one is ("answer", Answer).

    ("stage", name)   "searching", "reading" or "checking"
    ("token", text)   a piece of the draft answer
    """
    started = time.perf_counter()
    client = llm or OllamaClient(config)
    retrieval = None
    try:
        yield "stage", "searching"
        retrieval = retrieve(config, question, owner_id, document_ids, history, client)
        answer = yield from _answer(config, client, retrieval)
    except RagError as error:
        answer = Answer(ERROR, str(error), retrieval)
    finally:
        if llm is None:
            client.http.close()
    answer.retrieval = retrieval
    answer.total_seconds = time.perf_counter() - started
    yield "answer", answer


def _answer(config, llm, retrieval):
    if not retrieval.candidates:
        return Answer(REFUSED, NO_DOCUMENTS)
    if not retrieval.selected:
        return Answer(REFUSED, NOT_RELEVANT, checks=["No passage passed the relevance threshold."])

    # The embedding tokenizer counts a little differently from the language model, so leave a margin.
    budget = int((config.num_ctx - config.max_answer_tokens - 900) * 0.8)
    context, sources = prompts.build_context(retrieval.selected, budget, get_embedder(config).count_tokens)
    messages = prompts.build_messages(retrieval.processed, context)
    started = time.perf_counter()
    yield "stage", "reading"
    status, text = yield from _generate(llm, messages)
    if status == REFUSED:
        quotes = _second_look(llm, messages, [c.context_text for c in sources])
        if quotes:
            follow_up = prompts.WITH_QUOTES.format(quotes="\n".join(f"- {quote}" for quote in quotes))
            status, text = yield from _generate(llm, [*messages, {"role": "assistant", "content": "STATUS: NOT_FOUND"},
                                                      {"role": "user", "content": follow_up}])
    yield "stage", "checking"
    answer = _check(config, llm, status, text, sources, retrieval.processed)
    answer.generation_seconds = time.perf_counter() - started
    return answer


def _generate(llm, messages):
    """Stream one reply. The text is held back until the status line is complete."""
    raw, status = "", None
    for piece in llm.stream(messages):
        raw += piece
        if status is None:
            if "\n" not in raw.strip() and len(raw) < 120:
                continue
            status, rest = _split_status(raw)
            if rest and status != REFUSED:
                yield "token", rest
        elif status != REFUSED:
            yield "token", piece
    status, text = _split_status(raw)
    if not text and status != REFUSED:
        raise LLMError("The language model returned an empty answer. Try again.")
    return status, text


def _second_look(llm, messages, texts):
    """Small models give up too early on questions with several parts. Ask for proof that something is there.

    Only quotes that really are in the sources count, so the model cannot talk itself into an answer.
    """
    talk = [*messages, {"role": "assistant", "content": "STATUS: NOT_FOUND"}, {"role": "user", "content": prompts.SECOND_LOOK}]
    try:
        quotes = json.loads(llm.complete(talk, 250, prompts.SECOND_LOOK_SCHEMA))["quotes"]
    except (LLMError, ValueError, KeyError, TypeError) as error:
        logger.warning("The second look was skipped: %s", error)
        return []
    plain = [" ".join(text.lower().split()) for text in texts]
    return [q for q in quotes if len(q) >= 15 and any(" ".join(q.lower().split()).rstrip(".") in text for text in plain)]


def _split_status(raw):
    """Separate the status line from the reply. A reply without one is treated as an answer and checked."""
    raw = raw.strip()
    match = STATUS_LINE.match(raw)
    if not match:
        return ANSWERED, raw
    name = match.group(1).upper().replace(" ", "_")
    # Some models put the whole reply on the status line.
    return (REFUSED if name == "NOT_FOUND" else name.lower()), raw[match.end():].strip() or match.group(2).strip(" *.:-–")


def _check(config, llm, status, text, sources, question):
    if status == REFUSED:
        return Answer(REFUSED, NOT_STATED, checks=["The model found no answer in the retrieved passages."])
    texts = [f"{c.chunk.filename} {c.chunk.location}\n{c.context_text}" for c in sources]
    notes = []
    text, invalid = checks.remove_invalid_markers(text, len(sources))
    if invalid:
        notes.append(f"{invalid} citation(s) of sources that do not exist were removed.")
    if status == CLARIFY:
        return Answer(CLARIFY, checks.MARKER.sub("", text).strip(), checks=notes)

    sentences = [checks.MARKER.sub("", s).replace(" .", ".").strip() if checks.says_missing(s) and not checks.numbers_in(checks.MARKER.sub("", s))
                 else s for s in checks.answer_sentences(text)]
    if all(checks.says_missing(s) for s in sentences):
        return Answer(REFUSED, NOT_STATED, checks=["The reply only says what the documents do not contain."])
    rejected = {i for i, s in enumerate(sentences) if checks.unknown_numbers(s, texts, question)}
    if rejected:
        notes.append(f"{len(rejected)} sentence(s) contained a number that is not in the sources.")
    if config.verify_answers:
        unsupported = checks.verify_with_model(llm, question, sentences, texts)
        if unsupported is None:
            notes.append("The second check by the model could not run.")
        else:
            notes.append(f"Second check: {len(sentences) - len(unsupported)} of {len(sentences)} "
                         "sentence(s) confirmed in the sources.")
            rejected |= unsupported
    kept = [s for i, s in enumerate(sentences) if i not in rejected]

    # Every answer needs at least one real citation. Add the matching source if the model forgot it.
    if kept and not checks.cited_numbers(" ".join(kept)):
        for i, sentence in enumerate(kept):
            number = checks.best_source(sentence, texts)
            if number:
                kept[i] = f"{sentence} [{number}]"
    used = list(dict.fromkeys(checks.cited_numbers(" ".join(kept))))
    if not used:
        return Answer(REFUSED, NOT_VERIFIED, checks=[*notes, "No sentence could be linked to a source."])
    if rejected:
        text = "\n\n".join([" ".join(kept), REMOVED_PART])
        status = PARTIAL if status == ANSWERED else status
    elif set(checks.cited_numbers(text)) != set(used):
        text = " ".join(kept)
    if status == PARTIAL and not rejected and not any(checks.says_missing(s) for s in kept):
        status = ANSWERED
    text, citations = _citations(text, used, sources)
    notes.append("Every citation points to a retrieved passage.")
    return Answer(status, text, citations=citations, checks=notes)


def _citations(text, used, sources):
    """Renumber citations from 1 in the order they appear, and describe each source."""
    new = {old: position for position, old in enumerate(used, 1)}
    text = checks.MARKER.sub(lambda m: "".join(f"[{new[int(n)]}]" for n in m.group(1).split(",")), text)
    return text, [{"number": new[old], **sources[old - 1].as_dict()} for old in used]
