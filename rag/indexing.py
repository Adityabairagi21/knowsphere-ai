"""File on disk -> text -> chunks -> vectors -> ChromaDB."""
from dataclasses import dataclass
from pathlib import Path

from .chunking import chunk_segments
from .cleaning import clean_segments
from .embeddings import get_embedder
from .errors import DocumentError
from .extraction import EMPTY, extract
from .types import Chunk
from .vector_store import get_store


@dataclass
class IndexResult:
    chunks: list[Chunk]
    page_count: int | None
    warnings: list[str]


def index_document(config, path, *, owner_id, document_id, filename, file_type, uploaded_at=""):
    """Index one document. Calling it again replaces what was stored before."""
    extraction = extract(path, file_type)
    segments = clean_segments(extraction.segments)
    if not segments:
        raise DocumentError(EMPTY)
    embedder = get_embedder(config)
    chunks = chunk_segments(segments, document_id, config.chunk_strategy, config.chunk_size, config.chunk_overlap,
                            embedder.count_tokens, filename=filename, file_type=file_type, uploaded_at=uploaded_at)
    title = Path(filename).stem.replace("_", " ").replace("-", " ")
    texts, positions = [], []
    for position, chunk in enumerate(chunks):
        prefix = f"{title}: {chunk.section}" if chunk.section else title
        for window in embedder.windows(chunk.text, prefix[:120], config.embed_window):
            texts.append(window)
            positions.append(position)
    vectors = embedder.encode(texts)
    get_store(config).replace_document(owner_id, document_id, chunks, positions, vectors)
    return IndexResult(chunks, extraction.page_count, extraction.warnings)
