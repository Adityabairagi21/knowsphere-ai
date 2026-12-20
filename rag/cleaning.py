"""Clean extracted text without changing its meaning."""
import math
import re
import unicodedata
from collections import Counter
from dataclasses import replace

LIGATURES = {"\ufb00": "ff", "\ufb01": "fi", "\ufb02": "fl", "\ufb03": "ffi", "\ufb04": "ffl"}
# U+200C and U+200D are kept: Hindi and other Indian scripts need them.
INVISIBLE = re.compile(r"[\u00ad\u200b\u200e\u200f\u202a-\u202e\u2060-\u2069\ufeff]")
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f-\x9f]")
SPACES = re.compile(r"[ \t\u00a0\u2000-\u200a\u202f\u3000]+")
LIST_ITEM = re.compile(r"^\s*([-*•◦▪–]|\(?\d{1,3}[.)]|\(?[a-zA-Z][.)])\s+")
BROKEN_SENTENCE = re.compile(r"(?<=[^\n|]{45})(?<=[a-z0-9,;])\n\n(?=[a-z])")
WRAPPED_LINE = 45
EDGE_LINES = 2


def clean_text(text):
    """Normalise one page or section. Punctuation, numbers and symbols are kept.

    NFC is used, not NFKC, because NFKC would turn x² into x2.
    """
    for symbol, letters in LIGATURES.items():
        text = text.replace(symbol, letters)
    text = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    text = CONTROL.sub("", INVISIBLE.sub("", text))
    text = re.sub(r"(?<=[a-z])-\n(?=[a-z])", "", text)
    lines = [SPACES.sub(" ", line).strip() for line in text.split("\n")]
    text = re.sub(r"\n{3,}", "\n\n", _join_wrapped(lines))
    # Some PDF files store every line as its own paragraph: join a sentence that was cut in two.
    return BROKEN_SENTENCE.sub(" ", text).strip()


def _join_wrapped(lines):
    """Join lines that were only broken because the page was not wide enough."""
    result, last_length = [], 0
    for line in lines:
        wrapped = last_length >= WRAPPED_LINE and line and "|" not in line and not LIST_ITEM.match(line)
        if wrapped:
            result[-1] = f"{result[-1]} {line}"
        else:
            result.append(line)
        last_length = len(line)
    return "\n".join(result)


def _edge_key(line):
    return re.sub(r"\d+", "#", " ".join(line.lower().split()))


def remove_repeated_edges(segments):
    """Remove headers and footers: lines at the edge of at least 60% of the pages (3 or more)."""
    pages = [s for s in segments if s.page is not None and s.text.strip()]
    if len(pages) < 3:
        return segments
    counts = Counter()
    for segment in pages:
        lines = [line for line in segment.text.split("\n") if line.strip()]
        counts.update({_edge_key(line) for line in lines[:EDGE_LINES] + lines[-EDGE_LINES:]})
    repeated = {key for key, n in counts.items() if n >= max(3, math.ceil(len(pages) * 0.6)) and len(key) < 150}
    if not repeated:
        return segments
    return [replace(s, text=_strip_edges(s.text, repeated)) if s.page is not None else s for s in segments]


def _strip_edges(text, repeated):
    lines = text.split("\n")
    filled = [i for i, line in enumerate(lines) if line.strip()]
    edges = set(filled[:EDGE_LINES] + filled[-EDGE_LINES:])
    return "\n".join(line for i, line in enumerate(lines) if i not in edges or _edge_key(line) not in repeated)


def clean_segments(segments):
    """Clean every segment and drop the ones that end up empty."""
    cleaned = [replace(s, text=clean_text(s.text)) for s in remove_repeated_edges(segments)]
    return [s for s in cleaned if s.text]
