"""All RAG settings in one place. Defaults come from environment variables."""
import os
from dataclasses import dataclass, fields, replace
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
CHUNK_STRATEGIES = ("paragraph", "overlap", "fixed")


@dataclass(frozen=True)
class RagConfig:
    # Language model
    ollama_url: str = "http://127.0.0.1:11434"
    llm_model: str = "llama3.1"
    temperature: float = 0.1
    num_ctx: int = 8192
    max_answer_tokens: int = 700
    llm_timeout: int = 120
    # Embeddings
    embedding_model: str = "sentence-transformers/all-MiniLM-L6-v2"
    embedding_device: str = "cpu"
    embedding_batch: int = 32
    # Vector store
    chroma_dir: str = str(BASE_DIR / "storage" / "chroma")
    # Chunking (tokens of the embedding model)
    chunk_strategy: str = "paragraph"
    chunk_size: int = 800
    chunk_overlap: int = 120
    # Each chunk is embedded in pieces of this many tokens. Short pieces give clearer vectors, and text past
    # the model's limit (256 tokens) would be ignored. 0 = one vector per chunk, only for comparison.
    embed_window: int = 128
    # Retrieval
    top_k: int = 5
    threshold: float = 0.25
    candidates: int = 40
    hybrid: bool = True
    query_rewrite: bool = True
    query_expansion: bool = False
    mmr: bool = False
    mmr_lambda: float = 0.7
    compression: bool = False
    # Answer checks
    verify_answers: bool = True

    def __post_init__(self):
        problems = []
        if self.chunk_strategy not in CHUNK_STRATEGIES:
            problems.append(f"chunk_strategy must be one of {', '.join(CHUNK_STRATEGIES)}")
        if not 50 <= self.chunk_size <= 2000:
            problems.append("chunk_size must be between 50 and 2000")
        if not 0 <= self.chunk_overlap <= self.chunk_size // 2:
            problems.append("chunk_overlap must be between 0 and half of chunk_size")
        if self.embed_window and self.embed_window < 48:
            problems.append("embed_window must be 0 or at least 48")
        if not 1 <= self.top_k <= 20:
            problems.append("top_k must be between 1 and 20")
        if not 0 <= self.threshold <= 1:
            problems.append("threshold must be between 0 and 1")
        if not 0 <= self.temperature <= 2:
            problems.append("temperature must be between 0 and 2")
        if problems:
            raise ValueError("; ".join(problems))

    def with_(self, **changes):
        return replace(self, **changes)

    @classmethod
    def from_env(cls, env=None):
        """Read KNOWSPHERE_<FIELD>, for example KNOWSPHERE_TOP_K=8."""
        env = os.environ if env is None else env
        values = {}
        for field in fields(cls):
            raw = env.get(f"KNOWSPHERE_{field.name.upper()}", "").strip()
            if not raw:
                continue
            kind = type(field.default)
            try:
                values[field.name] = raw.lower() in ("1", "true", "yes", "on") if kind is bool else kind(raw)
            except ValueError as error:
                raise ValueError(f"KNOWSPHERE_{field.name.upper()} has an invalid value: {raw!r}") from error
        return cls(**values)
