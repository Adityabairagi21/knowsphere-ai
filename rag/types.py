"""Data passed between the stages of the pipeline."""
from dataclasses import dataclass, field


@dataclass
class Segment:
    """A page of a PDF, a section of a DOCX file, or a part of a text file."""

    text: str
    page: int | None = None
    section: str = ""


@dataclass
class Extraction:
    segments: list[Segment]
    page_count: int | None = None
    warnings: list[str] = field(default_factory=list)


@dataclass
class Chunk:
    document_id: str
    index: int
    text: str
    page: int | None = None
    section: str = ""
    filename: str = ""
    file_type: str = ""
    uploaded_at: str = ""
    tokens: int = 0

    @property
    def id(self):
        return f"{self.document_id}:{self.index}"

    @property
    def location(self):
        """Where the text is in the document, in words."""
        if self.page:
            return f"Page {self.page}"
        if self.section:
            return f"Section: {self.section}"
        return f"Part {self.index + 1}"


@dataclass
class Candidate:
    """A chunk that the search looked at, and what was decided about it."""

    chunk: Chunk
    similarity: float = 0.0
    keyword_score: float = 0.0
    rank_score: float = 0.0
    selected: bool = False
    reason: str = ""
    context_text: str = ""
    flagged_lines: int = 0

    def as_dict(self):
        return {
            "chunk_id": self.chunk.id,
            "document_id": self.chunk.document_id,
            "filename": self.chunk.filename,
            "page": self.chunk.page,
            "location": self.chunk.location,
            "text": self.chunk.text,
            "context_text": self.context_text,
            "similarity": round(self.similarity, 4),
            "keyword_score": round(self.keyword_score, 3),
            "rank_score": round(self.rank_score, 5),
            "selected": self.selected,
            "reason": self.reason,
            "flagged_lines": self.flagged_lines,
        }


@dataclass
class Retrieval:
    question: str
    processed: str
    queries: list[str]
    candidates: list[Candidate]
    seconds: float = 0.0

    @property
    def selected(self):
        return [c for c in self.candidates if c.selected]
