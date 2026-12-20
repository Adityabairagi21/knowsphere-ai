"""Split cleaned text into chunks.

fixed      equal pieces of words, no overlap. A simple baseline.
overlap    whole sentences, each chunk repeats the end of the one before it.
paragraph  whole paragraphs where they fit, sentences where they do not. The default.

A chunk never crosses a page or section, so its page number is always exact.
"""
import re

from .types import Chunk

ABBREVIATION = re.compile(r"(?:\b(?:Mr|Mrs|Ms|Dr|Prof|St|No|Nos|Fig|Eq|Sec|Vol|vs|etc|approx|Rs|e\.g|i\.e)|\b[A-Z])\.$")
SENTENCE_END = re.compile(r"(?<=[.!?\u0964])[\"')\]]?\s+(?=[\"'(\[]?[A-Z0-9\u0900-\u097f])")


def split_sentences(text):
    """Split into sentences. Line breaks also end a sentence, for lists and tables."""
    sentences = []
    for line in filter(None, (line.strip() for line in text.split("\n"))):
        start = 0
        for match in SENTENCE_END.finditer(line):
            if ABBREVIATION.search(line[start:match.start()].strip()):
                continue
            sentences.append(line[start:match.end()].strip())
            start = match.end()
        if line[start:].strip():
            sentences.append(line[start:].strip())
    return sentences


def _units(text, strategy, size, count):
    """Pieces that must stay whole, each with the separator that comes before it."""
    if strategy == "fixed":
        return [(word, " ", count(word)) for word in text.split()]
    units = []
    for paragraph in filter(None, (p.strip() for p in re.split(r"\n\s*\n", text))):
        tokens = count(paragraph)
        if strategy == "paragraph" and tokens <= size:
            units.append((paragraph, "\n\n", tokens))
            continue
        separator = "\n\n"
        for sentence in split_sentences(paragraph):
            tokens = count(sentence)
            if tokens <= size:
                units.append((sentence, separator, tokens))
            else:
                units.extend((word, separator if i == 0 else " ", count(word))
                             for i, word in enumerate(sentence.split()))
            separator = " "
    return units


def _tail(text, limit, count):
    """The last whole sentences of a chunk that fit in the overlap."""
    kept, total = [], 0
    for sentence in reversed(split_sentences(text)):
        total += count(sentence)
        if total > limit:
            break
        kept.insert(0, sentence)
    return " ".join(kept)


def split_text(text, strategy, size, overlap, count):
    """Split one page or section. `count` returns the number of tokens of a text."""
    chunks, current, total = [], "", 0
    for unit, separator, tokens in _units(text, strategy, size, count):
        if current and total + tokens > size:
            chunks.append(current)
            room = min(overlap, size - tokens)
            current = _tail(current, room, count) if strategy != "fixed" and room > 0 else ""
            total = count(current) if current else 0
        current = f"{current}{separator}{unit}" if current else unit
        total += tokens
    if current:
        chunks.append(current)
    return chunks


def chunk_segments(segments, document_id, strategy, size, overlap, count, **metadata):
    """Turn the segments of one document into numbered chunks with their metadata."""
    chunks = []
    for segment in segments:
        for text in split_text(segment.text, strategy, size, overlap, count):
            chunks.append(Chunk(
                document_id=str(document_id), index=len(chunks), text=text, page=segment.page,
                section=segment.section, tokens=count(text), **metadata,
            ))
    return chunks
