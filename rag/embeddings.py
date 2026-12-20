"""Sentence Transformers embeddings. Nothing here knows about the vector database."""
import logging
import threading

import numpy as np

from .errors import EmbeddingError

logger = logging.getLogger(__name__)
_models = {}
_lock = threading.Lock()


def get_embedder(config):
    """Return the shared model. It is loaded once per process, on first use."""
    key = (config.embedding_model, config.embedding_device)
    with _lock:
        if key not in _models:
            _models[key] = Embedder(config.embedding_model, config.embedding_device, config.embedding_batch)
        return _models[key]


class Embedder:
    def __init__(self, name, device="cpu", batch_size=32):
        self.name, self.device, self.batch_size = name, device, batch_size
        self.model = self._load()
        self.tokenizer = self.model.tokenizer
        # Text past this length is silently ignored by the model.
        self.max_tokens = int(self.model.max_seq_length or 256)
        # The fast tokenizer is not safe to call from two threads at once.
        self._tokenizer_lock = threading.RLock()
        self.dimension = None
        self.dimension = int(self.encode(["dimension check"]).shape[1])
        logger.info("Loaded %s (%s dimensions, %s tokens)", name, self.dimension, self.max_tokens)

    def _load(self):
        try:
            from sentence_transformers import SentenceTransformer

            try:
                return SentenceTransformer(self.name, device=self.device, local_files_only=True)
            except Exception:
                logger.info("%s is not on this computer yet. Downloading it.", self.name)
                return SentenceTransformer(self.name, device=self.device)
        except Exception as error:
            logger.exception("The embedding model failed to load")
            raise EmbeddingError(
                f"The embedding model {self.name} could not be loaded. "
                "Check the model name, and the internet connection on first use."
            ) from error

    def encode(self, texts):
        """Return one unit-length vector per text."""
        if not texts:
            return np.zeros((0, self.dimension), dtype=np.float32)
        # One batch at a time, so a question does not wait for a large upload to finish.
        batches = []
        for start in range(0, len(texts), self.batch_size):
            with self._tokenizer_lock:
                batches.append(self.model.encode(list(texts[start:start + self.batch_size]), normalize_embeddings=True,
                                                 show_progress_bar=False, convert_to_numpy=True))
        vectors = np.concatenate(batches).astype(np.float32)
        if vectors.ndim != 2 or len(vectors) != len(texts) or self.dimension not in (None, vectors.shape[1]):
            raise EmbeddingError(f"The embedding model returned vectors of an unexpected shape: {vectors.shape}.")
        if not np.isfinite(vectors).all():
            raise EmbeddingError("The embedding model returned invalid numbers.")
        return vectors

    def _tokens(self, text, offsets=False):
        with self._tokenizer_lock:
            return self.tokenizer(text, add_special_tokens=False, truncation=False, verbose=False,
                                  return_offsets_mapping=offsets)

    def count_tokens(self, text):
        return len(self._tokens(text)["input_ids"])

    def windows(self, text, prefix="", size=128):
        """Split a long text into overlapping pieces that the model can read in full.

        all-MiniLM-L6-v2 reads 256 tokens, so most of an 800-token chunk would be
        invisible to the search if the chunk were embedded in one go.
        """
        lead = f"{prefix}\n" if prefix else ""
        if not size:
            return [lead + text]
        size = max(32, min(size, self.max_tokens - 4 - (self.count_tokens(lead) if lead else 0)))
        overlap = size // 5
        spans = self._tokens(text, offsets=True)["offset_mapping"]
        if len(spans) <= size:
            return [lead + text]
        pieces, start = [], 0
        while True:
            end = min(start + size, len(spans))
            pieces.append(lead + text[spans[start][0]:spans[end - 1][1]])
            if end == len(spans):
                return pieces
            start = end - overlap
